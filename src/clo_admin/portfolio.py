"""Positions, and what agent notices and trades do to them.

The book starts from the positions held at the close of the last Due Period
and replays every change after that: purchases and sales, repayments, a
revolver drawing, margin changes, an amendment and a default. A position can
be read on two bases. On a trade date basis, which the tests use, a trade
counts once it is agreed (p.297). On a settlement date basis, which cash and
interest use, it counts once it settles.

Interest periods follow each loan's roll day and frequency, moved by the
modified following convention on the London and T2 calendar. Fixed rate bonds
accrue 30/360 on unmoved dates and pay on the next business day.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import pathlib

import pandas as pd

from .dates import Calendar, add_months, thirty_360, to_date, years_between
from .rates import Euribor, all_in_rate, loan_fixing_date
from .ratings import Tables, fitch_recovery_rate, moodys_recovery_rate

ROOT = pathlib.Path(__file__).resolve().parents[2]
BOOK_DIR = ROOT / "data" / "book"

FLAG_COLUMNS = ["cov_lite", "discount", "revolving"]


@dataclasses.dataclass(frozen=True)
class ParChange:
    position_id: str
    trade_date: dt.date
    settle_date: dt.date | None
    amount: float
    kind: str
    source: str


@dataclasses.dataclass(frozen=True)
class Period:
    start: dt.date
    end: dt.date
    pay: dt.date
    fixing: dt.date | None


def _dates(frame: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    frame = frame.copy()
    for col in columns:
        if col in frame:
            frame[col] = [to_date(v) if isinstance(v, str) and v else None for v in frame[col]]
    return frame


def _read(folder: pathlib.Path, name: str, dates: list[str] | None = None) -> pd.DataFrame:
    frame = pd.read_csv(folder / name, dtype=str, keep_default_na=False)
    return _dates(frame, dates or [])


def _float(value, default: float = 0.0) -> float:
    return float(value) if value not in ("", None) else default


@dataclasses.dataclass
class Book:
    """The made-up portfolio and everything that happened to it."""

    positions: pd.DataFrame
    notices: pd.DataFrame
    trades: pd.DataFrame
    rating_actions: pd.DataFrame
    prices: pd.DataFrame
    amortization: pd.DataFrame
    statement: pd.DataFrame
    expenses: pd.DataFrame
    opening: dict[str, str]
    sub_distributions: pd.DataFrame
    planted: pd.DataFrame
    proposed: pd.DataFrame

    def __post_init__(self):
        self.positions = self.positions.set_index("position_id", drop=False)
        self.notice_dates = dict(zip(self.notices["notice_id"], self.notices["notice_date"]))
        self.changes = self._par_changes()
        self.changes_by_position: dict[str, list[ParChange]] = {}
        for c in self.changes:
            self.changes_by_position.setdefault(c.position_id, []).append(c)
        self.margin_changes = self._margin_changes()
        self.maturity_changes = self._maturity_changes()
        self.defaults = {r.position_id: r.effective_date for r in self.notices.itertuples() if r.kind == "default"}

    # -- events --------------------------------------------------------------

    def _par_changes(self) -> list[ParChange]:
        out = []
        for t in self.trades.itertuples():
            sign = 1.0 if t.side == "buy" else -1.0
            out.append(ParChange(t.position_id, t.trade_date, t.settle_date, sign * float(t.par), t.side, t.trade_id))
        for n in self.notices.itertuples():
            if n.kind == "repayment":
                out.append(ParChange(n.position_id, n.effective_date, n.effective_date, -float(n.amount), "repayment", n.notice_id))
            elif n.kind == "drawdown":
                out.append(ParChange(n.position_id, n.effective_date, n.effective_date, float(n.amount), "drawdown", n.notice_id))
        return out

    def _margin_changes(self) -> dict[str, list[tuple[dt.date, float, str]]]:
        out: dict[str, list] = {}
        for n in self.notices.itertuples():
            if n.kind in ("margin_change", "amendment") and n.margin:
                out.setdefault(n.position_id, []).append((n.effective_date, float(n.margin), n.notice_id))
        for v in out.values():
            v.sort()
        return out

    def _maturity_changes(self) -> dict[str, list[tuple[dt.date, dt.date]]]:
        out: dict[str, list] = {}
        for n in self.notices.itertuples():
            if n.kind == "amendment" and n.new_maturity:
                out.setdefault(n.position_id, []).append((n.effective_date, to_date(n.new_maturity)))
        return out

    # -- one position ----------------------------------------------------------

    def margin(self, position_id: str, day: dt.date, known: dt.date | None = None) -> float:
        """Margin in effect on day, from changes notified by the known date."""
        pos = self.positions.loc[position_id]
        margin = _float(pos["margin"])
        for effective, new, source in self.margin_changes.get(position_id, []):
            if effective <= day and (known is None or self.notice_dates[source] <= known):
                margin = new
        return margin

    def maturity(self, position_id: str, day: dt.date) -> dt.date:
        maturity = to_date(self.positions.loc[position_id, "maturity"])
        for effective, new in self.maturity_changes.get(position_id, []):
            if effective <= day:
                maturity = new
        return maturity

    def is_defaulted(self, position_id: str, day: dt.date) -> bool:
        when = self.defaults.get(position_id)
        return when is not None and when <= day

    def funded(self, position_id: str, day: dt.date, basis: str = "settled") -> float:
        """Funded principal held at the end of day. The settled basis counts a
        trade from its settlement date, the trade basis from its trade date."""
        par = _float(self.positions.loc[position_id, "opening_par"])
        for c in self.changes_by_position.get(position_id, []):
            when = c.trade_date if basis == "trade" else c.settle_date
            if when is not None and when <= day:
                par += c.amount
        return max(par, 0.0) if abs(par) > 0.005 else 0.0

    def commitment(self, position_id: str, day: dt.date, basis: str = "settled") -> float:
        """A revolver's total commitment: drawn plus undrawn. Trades and
        repayments change it; drawings only move it from undrawn to drawn."""
        pos = self.positions.loc[position_id]
        if pos["revolving"] != "yes":
            return self.funded(position_id, day, basis)
        total = _float(pos["commitment"])
        for c in self.changes_by_position.get(position_id, []):
            if c.kind != "drawdown":
                when = c.trade_date if basis == "trade" else c.settle_date
                if when is not None and when <= day:
                    total += c.amount
        return total

    def periods(self, position_id: str, until: dt.date, cal: Calendar) -> list[Period]:
        """Interest periods from the one running at the start of the book to
        the first one that ends after until."""
        pos = self.positions.loc[position_id]
        start = to_date(pos["period_start"])
        months = int(pos["frequency"])
        roll = int(pos["roll_day"])
        fixed = pos["rate_type"] == "fixed"
        out, k = [], 0
        anchor = dt.date(start.year, start.month, 1)
        while True:
            u0 = add_months(anchor, k * months).replace(day=1)
            u1 = add_months(anchor, (k + 1) * months).replace(day=1)
            u0 = u0.replace(day=min(roll, _month_len(u0)))
            u1 = u1.replace(day=min(roll, _month_len(u1)))
            if fixed:
                a0, a1, pay = u0, u1, cal.following(u1)
                fixing = None
            else:
                a0 = start if k == 0 else cal.modified_following(u0)
                a1 = cal.modified_following(u1)
                pay = a1
                fixing = loan_fixing_date(a0, cal)
            out.append(Period(a0, a1, pay, fixing))
            if a1 > until:
                return out
            k += 1

    def base_rate(self, position_id: str, period: Period, euribor: Euribor) -> float:
        pos = self.positions.loc[position_id]
        if pos["rate_type"] == "fixed":
            return 0.0
        return euribor.fixing(pos["tenor"], period.fixing)

    def rate(self, position_id: str, period: Period, euribor: Euribor, known: dt.date | None = None) -> float:
        """All-in rate for a period: the fixing (floored) plus the margin in
        effect when the period starts, or the coupon for a fixed rate bond."""
        pos = self.positions.loc[position_id]
        if pos["rate_type"] == "fixed":
            return _float(pos["coupon"])
        floor = _float(pos["floor"], default=0.0) if pos["floor"] != "none" else None
        return all_in_rate(self.base_rate(position_id, period, euribor), self.margin(position_id, period.start, known), floor)

    def interest(self, position_id: str, period: Period, euribor: Euribor, known: dt.date | None = None) -> dict:
        """What the Issuer is owed for one interest period.

        Loans: each lender is paid for the days it held the loan (the pro rata
        interest settlement clause in LMA facility agreements), so the amount
        is the sum over days of funded principal x rate / 360. Bonds pay the
        whole coupon to the holder on the payment date; the part bought with
        the bond is Purchased Accrued Interest."""
        pos = self.positions.loc[position_id]
        rate = self.rate(position_id, period, euribor, known)
        if pos["rate_type"] == "fixed":
            par = self.funded(position_id, period.pay - dt.timedelta(days=1))
            return {"amount": par * rate * thirty_360(period.start, period.end), "rate": rate, "par_days": None,
                    "basis": "30/360", "par": par}
        par_days = sum(self.funded(position_id, d) for d in _each_day(period.start, period.end))
        return {"amount": par_days * rate / 360, "rate": rate, "par_days": par_days, "basis": "ACT/360",
                "par": self.funded(position_id, period.start)}

    # -- the whole book on a day ----------------------------------------------

    def held(self, day: dt.date, basis: str = "trade") -> list[str]:
        return [pid for pid in self.positions.index if self.commitment(pid, day, basis) > 0.005]

    def price(self, position_id: str, day: dt.date) -> float:
        """Market value as a share of par on the latest price date on or before day."""
        rows = self.prices[(self.prices["position_id"] == position_id) & (self.prices["date"] <= day)]
        if rows.empty:
            return _float(self.positions.loc[position_id, "purchase_price"])
        return float(rows.sort_values("date")["price"].iloc[-1])

    def ratings(self, obligor_id: str, day: dt.date, base: dict) -> dict:
        out = dict(base)
        actions = self.rating_actions[(self.rating_actions["obligor_id"] == obligor_id) & (self.rating_actions["date"] <= day)]
        for row in actions.sort_values("date").itertuples():
            for field in ("moodys_dpr", "moodys_rating", "fitch_rating"):
                value = getattr(row, field)
                if value:
                    out[field] = value
        return out

    def state(self, day: dt.date, tables: Tables, euribor: Euribor, cal: Calendar, basis: str = "trade",
              overrides: dict | None = None) -> pd.DataFrame:
        """Every position held at the end of day, with what the tests need.

        par is the Principal Balance: funded principal, plus undrawn
        commitments on a revolver (p.152)."""
        rows = []
        for pid in self.held(day, basis):
            pos = self.positions.loc[pid]
            base = {k: pos[k] for k in ("moodys_dpr", "moodys_rating", "fitch_rating")}
            rating = self.ratings(pos["obligor_id"], day, base)
            funded = self.funded(pid, day, basis)
            par = self.commitment(pid, day, basis)
            current = [p for p in self.periods(pid, day, cal) if p.start <= day < p.end]
            period = current[0] if current else None
            base_rate = self.base_rate(pid, period, euribor) if period is not None else 0.0
            row = {
                "position_id": pid,
                "obligor_id": pos["obligor_id"],
                "obligor": pos["obligor"],
                "facility": pos["facility"],
                "asset_type": pos["asset_type"],
                "rate_type": pos["rate_type"],
                "par": par,
                "funded": funded,
                "unfunded": par - funded,
                "margin": self.margin(pid, day) if pos["rate_type"] == "floating" else 0.0,
                "floor": _float(pos["floor"]) if pos["floor"] not in ("", "none") else None,
                "base_rate": base_rate,
                "coupon": _float(pos["coupon"]),
                "commitment_fee": _float(pos["commitment_fee"]),
                "maturity": self.maturity(pid, day),
                "moodys_dpr": rating["moodys_dpr"],
                "moodys_rating": rating["moodys_rating"],
                "fitch_rating": rating["fitch_rating"],
                "fitch_recovery_rating": pos["fitch_recovery_rating"],
                "country": pos["country"],
                "fitch_industry": pos["fitch_industry"],
                "moodys_industry": pos["moodys_industry"],
                "price": self.price(pid, day),
                "purchase_price": _float(pos["purchase_price"]),
                "defaulted": self.is_defaulted(pid, day),
            }
            for flag in FLAG_COLUMNS:
                row[flag] = pos[flag] == "yes"
            rows.append(row)
        frame = pd.DataFrame(rows)
        if overrides:
            for pid, changes in overrides.items():
                for key, value in changes.items():
                    frame.loc[frame["position_id"] == pid, key] = value
        frame["moodys_rr"] = [moodys_recovery_rate(tables, a, f, d) for a, f, d in
                              zip(frame["asset_type"], frame["moodys_rating"], frame["moodys_dpr"])]
        frame["fitch_rr"] = [fitch_recovery_rate(tables, a, r, c) for a, r, c in
                             zip(frame["asset_type"], frame["fitch_recovery_rating"], frame["country"])]
        frame["average_life"] = [self.average_life(pid, day, m, p) for pid, m, p in
                                 zip(frame["position_id"], frame["maturity"], frame["par"])]
        return frame.reset_index(drop=True)

    def average_life(self, position_id: str, day: dt.date, maturity: dt.date, par: float) -> float:
        """Average Life (p.291): each scheduled principal payment weighted by
        its time from day, in years rounded to the hundredth. Whatever is not
        amortized before maturity is repaid at maturity."""
        if par <= 0:
            return 0.0
        sched = self.amortization[(self.amortization["position_id"] == position_id) & (self.amortization["date"] > day)]
        weighted, left = 0.0, par
        for row in sched.sort_values("date").itertuples():
            amount = min(float(row.amount), left)
            weighted += round(years_between(day, row.date), 2) * amount
            left -= amount
        weighted += round(years_between(day, maturity), 2) * left
        return weighted / par


def _each_day(start: dt.date, end: dt.date):
    """Days from start (included) to end (excluded). A buyer accrues from the
    settlement date and the seller up to the day before it, so principal held
    at the end of each day is what accrues that day."""
    day = start
    while day < end:
        yield day
        day += dt.timedelta(days=1)


def _month_len(day: dt.date) -> int:
    import calendar

    return calendar.monthrange(day.year, day.month)[1]


def load_book(folder: pathlib.Path = BOOK_DIR) -> Book:
    folder = pathlib.Path(folder)
    opening = dict(_read(folder, "opening.csv")[["key", "value"]].itertuples(index=False, name=None))
    prices = _read(folder, "prices.csv", ["date"])
    prices["price"] = prices["price"].astype(float)
    amort = _read(folder, "amortization.csv", ["date"])
    amort["amount"] = amort["amount"].astype(float)
    statement = _read(folder, "statement.csv", ["value_date"])
    statement["amount"] = statement["amount"].astype(float)
    expenses = _read(folder, "expenses.csv", ["invoice_date", "paid_date"])
    expenses["amount"] = expenses["amount"].astype(float)
    subs = _read(folder, "sub_distributions.csv", ["date"])
    subs["amount"] = subs["amount"].astype(float)
    return Book(
        positions=_read(folder, "positions.csv", ["period_start"]),
        notices=_read(folder, "notices.csv", ["notice_date", "effective_date", "period_start", "period_end", "payment_date"]),
        trades=_read(folder, "trades.csv", ["trade_date", "settle_date"]),
        rating_actions=_read(folder, "rating_actions.csv", ["date"]),
        prices=prices,
        amortization=amort,
        statement=statement,
        expenses=expenses,
        opening=opening,
        sub_distributions=subs,
        planted=_read(folder, "planted_breaks.csv", ["value_date"]),
        proposed=_read(folder, "proposed_trades.csv"),
    )
