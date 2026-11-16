"""The cash the Issuer's accounts should see, worked out independently of the agents.

Each expected item is one movement on the Interest Account, the Principal
Account or the Revolving Reserve Account, with the date it should arrive, the
date the collateral administrator could first know about it, and the inputs
behind the amount so that a difference can be explained later.

Interest is our own calculation from the loan's terms, the ECB rate and the
days held, never the agent's figure. Agent notices are checked against it
separately (see notices.py). Where the deal sends money to the other account,
an internal transfer follows: Purchased Accrued Interest from the Interest
Account to the Principal Account, and delayed settlement compensation between
the two (Condition 3(k), pp.182-186).
"""

from __future__ import annotations

import dataclasses
import datetime as dt

import pandas as pd

from .dates import Calendar, long_date, short_date
from .portfolio import Book
from .rates import Euribor, cents
from .trades import Settlement, settle

ACCOUNTS = ("interest", "principal", "revolver")


@dataclasses.dataclass
class Item:
    item_id: str
    ref: str
    account: str
    value_date: dt.date
    known_date: dt.date
    amount: float
    kind: str
    description: str
    proceeds: str | None = None
    position_id: str | None = None
    canceled: dt.date | None = None
    calc: dict = dataclasses.field(default_factory=dict)


def _interest_ref(book: Book, position_id: str, period_end: dt.date) -> str:
    """The agent's payment reference for an interest payment, which the bank
    statement repeats. Falls back to our own key if no notice was sent."""
    rows = book.notices[(book.notices["kind"] == "interest") & (book.notices["position_id"] == position_id)
                        & (book.notices["period_end"] == period_end)]
    return rows["notice_id"].iloc[0] if len(rows) else f"{position_id}:{period_end.isoformat()}"


def settlements(book: Book, euribor: Euribor, lma: Calendar) -> dict[str, Settlement]:
    return {t.trade_id: settle(book, t, euribor, lma) for t in book.trades.itertuples()}


def expected_items(book: Book, euribor: Euribor, lma: Calendar, start: dt.date, end: dt.date,
                   first_payment_date: dt.date, deal_cal: Calendar) -> list[Item]:
    """Every movement the accounts should see from start to end."""
    items: list[Item] = []
    n = 0

    def add(**kw):
        nonlocal n
        n += 1
        items.append(Item(item_id=f"E{n:04d}", **kw))

    # The last Due Period's Interest Proceeds go to the Payment Account on the
    # Business Day before the Payment Date (Condition 3(k)(ii)(I), p.186).
    opening_interest = float(book.opening["interest_account"])
    transfer_day = deal_cal.add(first_payment_date, -1)
    add(ref=f"PD{first_payment_date:%Y%m%d}", account="interest", value_date=transfer_day, known_date=start,
        amount=-opening_interest, kind="transfer", description=f"Interest Proceeds to the Payment Account for {long_date(first_payment_date)}")

    # Interest and coupons, period by period.
    trade_by_position = {t.position_id: t for t in book.trades.itertuples() if t.side == "buy"}
    for pid in book.positions.index:
        pos = book.positions.loc[pid]
        for period in book.periods(pid, end, lma):
            if not (start <= period.pay <= end):
                continue
            calc = book.interest(pid, period, euribor)
            amount = cents(calc["amount"])
            if amount <= 0:
                continue
            bought = trade_by_position.get(pid)
            known = max(period.start, bought.trade_date) if bought is not None else period.start
            canceled = None
            default_day = book.defaults.get(pid)
            if default_day is not None and default_day <= period.pay:
                notice = book.notices[(book.notices["kind"] == "default") & (book.notices["position_id"] == pid)]
                canceled = notice["notice_date"].iloc[0]
            ref = _interest_ref(book, pid, period.end)
            calc.update(start=period.start, end=period.end, pay=period.pay, fixing=period.fixing,
                        margin=book.margin(pid, period.start), base=book.base_rate(pid, period, euribor))
            add(ref=ref, account="interest", value_date=period.pay, known_date=known, amount=amount, kind="interest",
                description=f"{pos['obligor']} {pos['facility']}: interest {short_date(period.start)} to {short_date(period.end)}",
                proceeds="interest", position_id=pid, canceled=canceled, calc=calc)
            # Purchased Accrued Interest goes back to the Principal Account (p.154).
            if bought is not None and pos["asset_type"] == "senior_secured_bond" and bought.settle_date is not None \
                    and period.start <= bought.settle_date < period.end:
                pai = cents(settle(book, bought, euribor, lma).accrued)
                for account, sign in (("interest", -1), ("principal", 1)):
                    add(ref=f"PAI-{bought.trade_id}", account=account, value_date=period.pay, known_date=bought.settle_date,
                        amount=sign * pai, kind="pai", description=f"{pos['obligor']}: Purchased Accrued Interest in the coupon",
                        proceeds="principal" if account == "principal" else "interest", position_id=pid)

    # Agent notices that move cash.
    for n_ in book.notices.itertuples():
        pos = book.positions.loc[n_.position_id] if n_.position_id in book.positions.index else None
        name = f"{pos['obligor']} {pos['facility']}" if pos is not None else n_.position_id
        if n_.kind == "repayment" and start <= n_.payment_date <= end:
            add(ref=n_.notice_id, account="principal", value_date=n_.payment_date, known_date=n_.notice_date,
                amount=float(n_.amount), kind="repayment", description=f"{name}: {n_.detail[0].lower() + n_.detail[1:]}", proceeds="principal",
                position_id=n_.position_id, calc={"amount": float(n_.amount)})
        elif n_.kind in ("commitment_fee", "amendment") and n_.amount:
            if not (start <= n_.payment_date <= end):
                continue
            amount = commitment_fee(book, n_, lma) if n_.kind == "commitment_fee" else float(n_.amount)
            label = "commitment fee" if n_.kind == "commitment_fee" else "consent fee"
            add(ref=n_.notice_id, account="interest", value_date=n_.payment_date, known_date=n_.notice_date,
                amount=cents(amount), kind="fee", description=f"{name}: {label}", proceeds="interest",
                position_id=n_.position_id, calc={"amount": amount})
        elif n_.kind == "drawdown" and start <= n_.effective_date <= end:
            add(ref=n_.notice_id, account="revolver", value_date=n_.effective_date, known_date=n_.notice_date,
                amount=-float(n_.amount), kind="drawdown", description=f"{name}: drawing funded from the Revolving Reserve Account",
                position_id=n_.position_id)

    # Trade settlements, with delayed compensation moved to the Interest Account.
    for trade_id, s in settlements(book, euribor, lma).items():
        trade = book.trades.set_index("trade_id").loc[trade_id]
        pos = book.positions.loc[trade["position_id"]]
        if s.settle_date is None or not (start <= s.settle_date <= end):
            continue
        what = "purchase" if s.side == "buy" else "sale"
        add(ref=trade_id, account="principal", value_date=s.settle_date, known_date=trade["trade_date"],
            amount=cents(s.principal_cash), kind="trade", proceeds="principal", position_id=trade["position_id"],
            description=f"{pos['obligor']} {pos['facility']}: {what} of {float(trade['par']):,.0f} at {100 * float(trade['price']):.3f}",
            calc={"settlement": s})
        if abs(s.interest_transfer) >= 0.005:
            for account, sign in (("principal", -1), ("interest", 1)):
                add(ref=trade_id, account=account, value_date=s.settle_date, known_date=trade["trade_date"],
                    amount=cents(sign * s.interest_transfer), kind="delayed_compensation",
                    proceeds="interest" if account == "interest" else "principal", position_id=trade["position_id"],
                    description=f"{pos['obligor']}: delayed settlement compensation ({s.delay_days} days)",
                    calc={"settlement": s})

    # Expenses paid during the Due Period count against the Senior Expenses Cap.
    for e in book.expenses.itertuples():
        if e.paid_date is not None and start <= e.paid_date <= end:
            add(ref=e.invoice_id, account="interest", value_date=e.paid_date, known_date=e.invoice_date,
                amount=-float(e.amount), kind="expense", description=f"{e.payee}: {e.description}")
    return items


def commitment_fee(book: Book, notice, cal: Calendar) -> float:
    """Undrawn commitment x fee rate x days / 360, day by day over the fee period."""
    pid = notice.position_id
    rate = float(book.positions.loc[pid, "commitment_fee"])
    total, day = 0.0, notice.period_start
    while day < notice.period_end:
        total += (book.commitment(pid, day) - book.funded(pid, day)) * rate / 360
        day += dt.timedelta(days=1)
    return total


def items_frame(items: list[Item]) -> pd.DataFrame:
    rows = [{k: v for k, v in dataclasses.asdict(i).items() if k != "calc"} for i in items]
    return pd.DataFrame(rows)


def balance(items: list[Item], account: str, day: dt.date, opening: float = 0.0) -> float:
    """Expected balance at the end of day, counting items known by then."""
    return opening + sum(i.amount for i in items if i.account == account and i.value_date <= day
                         and i.known_date <= day and (i.canceled is None or i.canceled > day))
