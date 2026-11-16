"""One quarter of collateral administration, from the first day of the Due
Period to the Payment Date.

    1. Work out the cash every account should see, from our own figures.
    2. Check every agent notice against them.
    3. Reconcile the bank statement every business day and explain each break.
    4. Run the tests at each month end and on the Determination Date.
    5. Run the Payment Date waterfall.
    6. Show what the quarter's downgrade and default did to the tests, check
       two proposed trades against the reinvestment criteria, and run the
       waterfall again with a stress that breaks a test.
"""

from __future__ import annotations

import dataclasses
import datetime as dt

import pandas as pd

from . import compliance as cmp
from . import waterfall as wf
from .dates import Calendar, act_360, calendars, days_30_360, determination_date, due_period, payment_date
from .ledger import Item, expected_items, settlements
from .notices import check_notices
from .portfolio import Book, load_book
from .rates import Euribor, note_interest
from .ratings import Tables, fitch_recovery_rate, load_tables, moodys_recovery_rate
from .recon import reconcile, root_causes
from .terms import RATED, Deal, load_deal

PAYMENT_DATE = dt.date(2025, 4, 15)
PREVIOUS_PAYMENT_DATE = dt.date(2025, 1, 15)
STRESS_SHARE = 0.075
STRESS_PRICE = 0.40


@dataclasses.dataclass
class Results:
    deal: Deal
    book: Book
    start: dt.date
    determination_date: dt.date
    payment_date: dt.date
    items: list[Item]
    settlements: dict
    checks: pd.DataFrame
    breaks: pd.DataFrame
    daily: pd.DataFrame
    planted: pd.DataFrame
    tests: dict[dt.date, cmp.TestResults]
    snapshots: dict[dt.date, cmp.Snapshot]
    interest: dict
    waterfall: dict
    waterfall_inputs: wf.Inputs
    irr: dict
    events: pd.DataFrame
    proposals: dict
    stress: dict
    settled_principal_low: tuple[dt.date, float]


def _opening(book: Book) -> dict[str, float]:
    return {"interest": float(book.opening["interest_account"]), "principal": float(book.opening["principal_account"]),
            "revolver": float(book.opening["revolver_account"])}


def principal_cash(book: Book, items: list[Item], sett: dict, day: dt.date) -> float:
    """The Principal Account on a trade date basis: what our books say has
    settled, plus the price of sales agreed but not settled, less the price of
    purchases agreed but not settled (p.297)."""
    settled = float(book.opening["principal_account"]) + sum(
        i.amount for i in items if i.account == "principal" and i.value_date <= day and i.known_date <= day)
    pending = 0.0
    for t in book.trades.itertuples():
        if t.trade_date <= day and (t.settle_date is None or t.settle_date > day):
            s = sett[t.trade_id]
            pending += (-1 if t.side == "buy" else 1) * (s.price_amount + s.accrued)
    return settled + pending


def unpaid_purchased_interest(book: Book, sett: dict, day: dt.date, cal: Calendar) -> float:
    """Accrued interest bought with Principal Proceeds and not yet received
    with a coupon: ACPA item (g)."""
    total = 0.0
    for t in book.trades.itertuples():
        s = sett[t.trade_id]
        if t.side != "buy" or s.accrued <= 0 or t.settle_date is None or t.settle_date > day:
            continue
        period = next(p for p in book.periods(t.position_id, day, cal) if p.start <= t.settle_date < p.end)
        if period.pay > day:
            total += s.accrued
    return total


def snapshot(book: Book, deal: Deal, tables: Tables, euribor: Euribor, lma: Calendar, items, sett, day: dt.date,
             note_euribor: float, interest: dict | None = None) -> cmp.Snapshot:
    positions = book.state(day, tables, euribor, lma, "trade")
    notes = {c: deal.notes[c].principal for c in RATED}
    return cmp.Snapshot(day, positions, principal_cash(book, items, sett, day), notes, note_euribor,
                        unpaid_pai=unpaid_purchased_interest(book, sett, day, lma), interest=interest)


def compare_planted(breaks: pd.DataFrame, planted: pd.DataFrame) -> pd.DataFrame:
    """Each planted error and the break that found it, matched on category,
    account, date and amount."""
    rows = []
    for p in planted.itertuples():
        hits = breaks[(breaks["category"] == p.category) & (breaks["account"] == p.account)
                      & (breaks["since"] == p.value_date) & ((breaks["amount"] - float(p.amount)).abs() < 0.01)]
        rows.append({"break_id": p.break_id, "category": p.category, "what": p.what, "planted_status": p.status,
                     "found": hits["break_id"].iloc[0] if len(hits) else "", "found_status": hits["status"].iloc[0] if len(hits) else ""})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# The waterfall's inputs

def senior_expenses_cap(deal: Deal, book: Book, start: dt.date, end: dt.date, collateral_balance: float) -> dict:
    """Senior Expenses Cap (p.161): EUR 300,000 a year on 30/360, plus 0.025%
    a year of the Aggregate Collateral Balance on the Determination Date on
    Actual/360, plus what the last three Payment Dates left unused."""
    fixed = deal.number("senior_expenses_cap_fixed") * days_30_360(start, end + dt.timedelta(days=1)) / 360
    variable = deal.number("senior_expenses_cap_rate") * collateral_balance * act_360(start, end + dt.timedelta(days=1))
    carry = sum(float(v) for k, v in book.opening.items() if k.startswith("unused_cap_"))
    return {"fixed": fixed, "variable": variable, "carry_forward": carry, "total": fixed + variable + carry}


def interest_summary(book: Book, items: list[Item], breaks: pd.DataFrame, dd: dt.date) -> dict:
    """Interest Proceeds the Payment Date can use: the Interest Account at the
    Determination Date less cash that is not ours to pay out yet (unidentified,
    duplicated or misallocated amounts). Amounts still owed to the Issuer are
    not cash and wait for the next period."""
    st = book.statement
    statement_balance = float(book.opening["interest_account"]) + st.loc[(st["account"] == "interest") & (st["value_date"] <= dd), "amount"].sum()
    open_ = breaks[(breaks["status"] == "open") & (breaks["account"] == "interest")] if len(breaks) else breaks
    suspense = float(open_.loc[open_["amount"] > 0, "amount"].sum()) if len(open_) else 0.0
    owed = float(-open_.loc[open_["amount"] < 0, "amount"].sum()) if len(open_) else 0.0
    by_kind = {}
    for i in items:
        if i.account == "interest" and i.value_date <= dd and (i.canceled is None or i.canceled > dd) and i.kind != "transfer":
            by_kind[i.kind] = by_kind.get(i.kind, 0.0) + i.amount
    receivable = float(-open_.loc[(open_["amount"] < 0) & open_["ref"].isin({i.ref for i in items if i.kind in ("interest", "fee")}), "amount"].sum()) if len(open_) else 0.0
    return {"statement_balance": statement_balance, "suspense": suspense, "owed": owed,
            "available": statement_balance - suspense, "by_kind": by_kind, "scheduled_receivable": receivable}


def build_inputs(deal: Deal, book: Book, interest: dict, acpa: float, ica: float, collateral_balance_dd: float,
                 collateral_balance_start: float, start: dt.date, dd: dt.date, pd_: dt.date, principal_available: float,
                 irr_needed: float) -> wf.Inputs:
    cap = senior_expenses_cap(deal, book, start, dd, collateral_balance_dd)
    exp = book.expenses
    unpaid = exp[exp["paid_date"].isna()]
    paid = exp[exp["paid_date"].notna() & (exp["paid_date"] >= start) & (exp["paid_date"] <= dd)]
    days = (dd - start).days + 1
    euribor = deal.note_euribor(PREVIOUS_PAYMENT_DATE)
    notes = {c: deal.notes[c].principal for c in RATED}
    note_rates = {c: euribor + deal.notes[c].margin for c in RATED}
    ceiling = deal.number("expense_reserve_fixed") + deal.number("expense_reserve_rate") * collateral_balance_dd
    return wf.Inputs(
        payment_date=pd_,
        in_reinvestment_period=dd <= deal.date("reinvestment_period_end"),
        interest_available=interest["available"],
        principal_available=principal_available,
        issuer_fee=deal.number("issuer_fee"),
        taxes=float(unpaid.loc[unpaid["kind"] == "tax", "amount"].sum()),
        trustee_due=float(unpaid.loc[unpaid["kind"] == "trustee", "amount"].sum()),
        admin_due=[(k.split("_")[1], r.payee, float(r.amount)) for k, r in ((r.kind, r) for r in unpaid.itertuples()) if k.startswith("admin")],
        senior_expenses_cap=cap["total"],
        expenses_paid_in_period=float(paid["amount"].sum()),
        expense_reserve_room=max(0.0, ceiling - float(book.opening["expense_reserve"])),
        senior_im_fee=deal.number("senior_im_fee") * collateral_balance_start * days / 360,
        sub_im_fee=deal.number("sub_im_fee") * collateral_balance_start * days / 360,
        note_balances=notes,
        note_interest={c: note_interest(notes[c], euribor, deal.notes[c].margin, PREVIOUS_PAYMENT_DATE, pd_) for c in RATED},
        note_rates=note_rates,
        period_fraction=act_360(PREVIOUS_PAYMENT_DATE, pd_),
        deferred_interest={c: 0.0 for c in RATED},
        acpa=acpa,
        interest_coverage_amount=ica,
        pv_required={r.test: r.required for r in deal.coverage.itertuples() if r.kind == "par_value"},
        ic_required={r.test: r.required for r in deal.coverage.itertuples() if r.kind == "interest_coverage"},
        reinvestment_level=deal.number("reinvestment_test"),
        reinvestment_share=deal.number("reinvestment_diversion"),
        sub_needed_for_threshold=irr_needed,
        incentive_share=deal.number("incentive_fee_share"),
    )


def senior_amounts(steps: pd.DataFrame) -> float:
    """What clauses (A) to (H) pay: deducted in the Interest Coverage Amount (p.142)."""
    return float(steps.loc[(steps["priority"] == "interest") & steps["clause"].isin(list("ABCDEFGH")), "paid"].sum())


def irr_position(deal: Deal, book: Book, pd_: dt.date, paying: float = 0.0) -> dict:
    """The Subordinated Notes against the 12% IRR threshold: the issue price
    paid on the Issue Date, then every distribution so far."""
    sub = deal.notes["Sub"]
    flows = [(deal.date("issue_date"), -sub.principal * sub.issue_price)]
    flows += [(r.date, float(r.amount)) for r in book.sub_distributions.itertuples()]
    needed = wf.threshold_shortfall(flows, pd_, deal.number("incentive_fee_irr"))
    after = flows + [(pd_, paying)] if paying else flows
    return {"flows": flows, "needed": needed, "irr_to_date": wf.xirr(after) if len(after) > 1 else None}


# ---------------------------------------------------------------------------
# What-ifs

def pro_forma(s: cmp.Snapshot, drop: dict[str, float] | None = None, add: list[dict] | None = None,
              cash: float = 0.0, overrides: dict | None = None, interest_extra: float = 0.0) -> cmp.Snapshot:
    """A copy of a snapshot with par sold, positions added, cash moved and
    fields overridden."""
    p = s.positions.copy()
    for pid, par in (drop or {}).items():
        mask = p["position_id"] == pid
        p.loc[mask, "par"] = p.loc[mask, "par"] - par
        p.loc[mask, "funded"] = p.loc[mask, "funded"] - par
    p = p[p["par"] > 0.005]
    for pid, changes in (overrides or {}).items():
        for k, v in changes.items():
            p.loc[p["position_id"] == pid, k] = v
    if add:
        p = pd.concat([p, pd.DataFrame(add)], ignore_index=True)
    interest = None
    if s.interest is not None:
        interest = dict(s.interest)
        interest["coverage_amount"] = s.interest["coverage_amount"] + interest_extra
    return cmp.Snapshot(s.as_of, p.reset_index(drop=True), s.principal_cash + cash, s.note_balances, s.note_euribor,
                        s.unpaid_pai, interest)


KEY_TESTS = [
    ("Class A/B Par Value", "coverage"), ("Class C Par Value", "coverage"), ("Class D Par Value", "coverage"),
    ("Class E Par Value", "coverage"), ("Reinvestment Test (Class F Par Value)", "coverage"),
    ("Class A/B Interest Coverage", "coverage"), ("Class D Interest Coverage", "coverage"),
    ("Moody's Maximum Weighted Average Rating Factor", "quality"), ("Moody's Minimum Weighted Average Spread", "quality"),
    ("Moody's Minimum Weighted Average Recovery Rate", "quality"), ("Moody's Minimum Diversity", "quality"),
    ("Fitch Maximum Weighted Average Rating Factor", "quality"),
    ("moodys_caa", "profile"), ("fitch_ccc", "profile"),
]


def key_values(r: cmp.TestResults) -> dict[str, float]:
    out = {}
    cov = r.coverage.set_index("test")
    qual = r.quality.set_index("test")
    prof = r.profile.set_index("measure")
    for name, where in KEY_TESTS:
        if where == "coverage" and name in cov.index:
            out[name] = float(cov.loc[name, "ratio"])
        elif where == "quality":
            out[name] = float(qual.loc[name, "value"])
        elif where == "profile":
            out[name] = float(prof.loc[name, "raw"])
    out["ACPA"] = r.acpa["total"]
    return out


def event_effects(base: cmp.Snapshot, base_results: cmp.TestResults, book: Book, deal: Deal, tables: Tables,
                  euribor: Euribor, lma: Calendar, items: list[Item], sett: dict) -> pd.DataFrame:
    """The Determination Date tests with each credit event undone."""
    rating_rows = book.rating_actions.sort_values("date")
    down = rating_rows.iloc[0]
    positions = book.positions
    z_ids = list(positions.loc[positions["obligor_id"] == down["obligor_id"], "position_id"])
    overrides = {pid: {"moodys_dpr": positions.loc[pid, "moodys_dpr"], "moodys_rating": positions.loc[pid, "moodys_rating"],
                       "fitch_rating": positions.loc[pid, "fitch_rating"]} for pid in z_ids}
    no_downgrade = pro_forma(base, overrides=overrides)
    for pid in z_ids:
        row = no_downgrade.positions["position_id"] == pid
        no_downgrade.positions.loc[row, "moodys_rr"] = moodys_recovery_rate(tables, positions.loc[pid, "asset_type"],
                                                                             positions.loc[pid, "moodys_rating"], positions.loc[pid, "moodys_dpr"])
    # Undo the default: keep the loan at its pre-default ratings and price,
    # cancel its sale, and count the interest it would have paid.
    w = next(iter(book.defaults))
    before = book.defaults[w] - dt.timedelta(days=1)
    w_row = book.state(before, tables, euribor, lma, "trade")
    w_row = w_row[w_row["position_id"] == w].copy()
    sale = next(t for t in book.trades.itertuples() if t.position_id == w and t.side == "sell")
    missed = sum(i.amount for i in items if i.position_id == w and i.canceled is not None and i.value_date <= base.as_of)
    no_default = pro_forma(base, add=w_row.to_dict("records"), cash=-sett[sale.trade_id].price_amount, interest_extra=missed)
    rows = []
    for label, snap in (("As reported", base), ("Without the downgrade", no_downgrade), ("Without the default", no_default)):
        res = base_results if snap is base else cmp.run_tests(snap, deal, tables)
        rows.append({"case": label, **key_values(res)})
    frame = pd.DataFrame(rows).set_index("case")
    frame.attrs["downgrade_obligor"] = positions.loc[z_ids[0], "obligor"]
    frame.attrs["default_obligor"] = positions.loc[w, "obligor"]
    frame.attrs["missed_interest"] = missed
    frame.attrs["sale_price"] = float(sale.price)
    return frame


def _new_position(row: pd.Series, tables: Tables, as_of: dt.date) -> dict:
    par = float(row["par"])
    rating = row["moodys_dpr"]
    return {
        "position_id": row["position_id"], "obligor_id": "Q" + row["position_id"], "obligor": row["obligor"],
        "facility": row["facility"], "asset_type": "senior_secured_loan", "rate_type": "floating", "par": par, "funded": par,
        "unfunded": 0.0, "margin": float(row["margin"]), "floor": 0.0, "base_rate": 0.0, "coupon": 0.0, "commitment_fee": 0.0,
        "maturity": dt.date.fromisoformat(row["maturity"]), "moodys_dpr": rating, "moodys_rating": rating,
        "fitch_rating": row["fitch_rating"], "fitch_recovery_rating": "", "country": row["country"],
        "fitch_industry": row["fitch_industry"], "moodys_industry": row["moodys_industry"], "price": float(row["price"]),
        "purchase_price": float(row["price"]), "defaulted": False, "cov_lite": False, "discount": False, "revolving": False,
        "moodys_rr": moodys_recovery_rate(tables, "senior_secured_loan", rating, rating),
        "fitch_rr": fitch_recovery_rate(tables, "senior_secured_loan", "", row["country"]),
        "average_life": round((dt.date.fromisoformat(row["maturity"]) - as_of).days / 365, 2),
    }


def check_proposal(base: cmp.Snapshot, before: cmp.TestResults, rows: pd.DataFrame, deal: Deal, tables: Tables) -> dict:
    """The reinvestment criteria for a sale and purchase on the Determination
    Date (pp.303-305). Each Coverage Test (other than the Class F par value
    test), Portfolio Profile Test and Collateral Quality Test must pass after
    the trade or, if it was failing, be maintained or improved; the par of the
    portfolio must be kept; and the Principal Account may not go more than 5%
    of the Target Par Amount below zero."""
    drop, add, cash = {}, [], 0.0
    for r in rows.itertuples():
        if r.side == "sell":
            drop[r.position_id] = float(r.par)
            cash += float(r.par) * float(r.price)
        else:
            add.append(_new_position(pd.Series(r._asdict()), tables, base.as_of))
            cash -= float(r.par) * float(r.price)
    after_snap = pro_forma(base, drop=drop, add=add, cash=cash)
    after = cmp.run_tests(after_snap, deal, tables)
    checks = []

    def judge(name, b, a, passed_b, passed_a, kind):
        better = a >= b - 1e-12 if kind == "min" else a <= b + 1e-12
        if passed_a:
            verdict = "passes"
        elif not passed_b and better:
            verdict = "fails, but maintained or improved"
        else:
            verdict = "fails and gets worse" if not passed_b else "breaks"
        checks.append({"test": name, "before": b, "after": a, "verdict": verdict, "ok": passed_a or (not passed_b and better)})

    cov_b, cov_a = before.coverage.set_index("test"), after.coverage.set_index("test")
    for name in cov_b.index:
        if name.startswith("Class F") or not cov_b.loc[name, "applies"]:
            continue
        judge(name, cov_b.loc[name, "ratio"], cov_a.loc[name, "ratio"], cov_b.loc[name, "passed"], cov_a.loc[name, "passed"], "min")
    q_b, q_a = before.quality.set_index("test"), after.quality.set_index("test")
    for name in q_b.index:
        judge(name, q_b.loc[name, "value"], q_a.loc[name, "value"], q_b.loc[name, "passed"], q_a.loc[name, "passed"], q_b.loc[name, "kind"])
    p_b, p_a = before.profile.set_index("test"), after.profile.set_index("test")
    for name in p_b.index:
        judge(name, p_b.loc[name, "value"], p_a.loc[name, "value"], p_b.loc[name, "passed"], p_a.loc[name, "passed"], p_b.loc[name, "kind"])
    apb_b, apb_a = before.principal_balance, after.principal_balance
    target = deal.number("target_par")
    par_ok = apb_a >= apb_b - 0.005 or apb_a + after_snap.principal_cash > target
    checks.append({"test": "Aggregate Principal Balance kept", "before": apb_b, "after": apb_a,
                   "verdict": "passes" if par_ok else "breaks", "ok": par_ok})
    floor = -deal.number("max_negative_principal") * target
    cash_ok = after_snap.principal_cash >= floor
    checks.append({"test": "Principal Account not below -5% of Target Par", "before": base.principal_cash,
                   "after": after_snap.principal_cash, "verdict": "passes" if cash_ok else "breaks", "ok": cash_ok})
    frame = pd.DataFrame(checks)
    return {"rows": rows, "checks": frame, "allowed": bool(frame["ok"].all()), "after": after,
            "blocking": list(frame.loc[~frame["ok"], "test"])}


def stress_case(base: cmp.Snapshot, deal: Deal, tables: Tables) -> tuple[cmp.Snapshot, list[str]]:
    """The weakest 7.5% of the portfolio by par defaults and is marked at 40:
    every Caa loan, then the lowest-priced B3 loans."""
    p = base.positions[~base.positions["defaulted"]].copy()
    p["rank"] = [0 if r.startswith("Caa") else 1 if r == "B3" else 2 for r in p["moodys_rating"]]
    p = p.sort_values(["rank", "price", "position_id"])
    target = STRESS_SHARE * p["par"].sum()
    chosen, total = [], 0.0
    for r in p.itertuples():
        if total >= target:
            break
        chosen.append(r.position_id)
        total += r.par
    overrides = {pid: {"defaulted": True, "price": STRESS_PRICE, "moodys_dpr": "Ca", "moodys_rating": "Ca", "fitch_rating": "C"}
                 for pid in chosen}
    return pro_forma(base, overrides=overrides), chosen


# ---------------------------------------------------------------------------

def run(euribor: Euribor, deal: Deal | None = None, book: Book | None = None, tables: Tables | None = None) -> Results:
    deal = deal or load_deal()
    book = book or load_book()
    tables = tables or load_tables()
    deal_cal, lma = calendars()
    pd_ = payment_date(PAYMENT_DATE.year, PAYMENT_DATE.month, deal_cal)
    start, dd = due_period(pd_, PREVIOUS_PAYMENT_DATE, deal_cal, int(deal.number("determination_lag")))
    assert dd == determination_date(pd_, deal_cal)
    note_euribor = deal.note_euribor(PREVIOUS_PAYMENT_DATE)

    items = expected_items(book, euribor, lma, start, dd, PREVIOUS_PAYMENT_DATE, deal_cal)
    sett = settlements(book, euribor, lma)
    checks = check_notices(book, euribor, lma)
    breaks, daily = reconcile(items, book.statement, deal_cal, start, dd, _opening(book))
    if len(breaks):
        breaks["root_cause"] = root_causes(breaks, items, book.statement, checks)
    planted = compare_planted(breaks, book.planted)
    settled = daily[daily["account"] == "principal"]
    low = settled.loc[settled["expected"].idxmin()]

    # Month-end measurement dates and the Determination Date.
    month_ends = [deal_cal.preceding(_last_day(dd.year, m)) for m in (1, 2)]
    tests, snaps = {}, {}
    for day in month_ends:
        snaps[day] = snapshot(book, deal, tables, euribor, lma, items, sett, day, note_euribor)
        tests[day] = cmp.run_tests(snaps[day], deal, tables)

    # Interest Proceeds and the Interest Coverage Amount on the Determination Date.
    interest = interest_summary(book, items, breaks, dd)
    opening_snap = snapshot(book, deal, tables, euribor, lma, items, sett, start - dt.timedelta(days=1), note_euribor)
    acb_start = cmp.collateral_balance(opening_snap, "lower")
    dd_plain = snapshot(book, deal, tables, euribor, lma, items, sett, dd, note_euribor)
    acpa_dd = cmp.adjusted_collateral_principal_amount(dd_plain, deal)["total"]
    acb_dd = cmp.collateral_balance(dd_plain, "lower")
    irr = irr_position(deal, book, pd_)
    principal_available = max(0.0, float(settled.iloc[-1]["expected"]))
    inputs = build_inputs(deal, book, interest, acpa_dd, 0.0, acb_dd, acb_start, start, dd, pd_, principal_available, irr["needed"])
    first = wf.run(inputs, deal)
    ica = interest["available"] + interest["scheduled_receivable"] - senior_amounts(first["steps"])
    inputs = dataclasses.replace(inputs, interest_coverage_amount=ica)
    result = wf.run(inputs, deal)
    note_due = inputs.note_interest
    snaps[dd] = dataclasses.replace(dd_plain, interest={"coverage_amount": ica, "note_interest": note_due})
    tests[dd] = cmp.run_tests(snaps[dd], deal, tables)
    irr = irr_position(deal, book, pd_, result["sub_paid"])
    irr["needed_before"] = inputs.sub_needed_for_threshold

    events = event_effects(snaps[dd], tests[dd], book, deal, tables, euribor, lma, items, sett)
    proposals = {}
    for key, rows in book.proposed.groupby("proposal"):
        proposals[key] = check_proposal(snaps[dd], tests[dd], rows, deal, tables)
    stressed, chosen = stress_case(snaps[dd], deal, tables)
    stressed_tests = cmp.run_tests(stressed, deal, tables)
    s_inputs = dataclasses.replace(inputs, acpa=stressed_tests.acpa["total"])
    stress = {"snapshot": stressed, "tests": stressed_tests, "chosen": chosen, "waterfall": wf.run(s_inputs, deal),
              "inputs": s_inputs, "par": float(stressed.positions.loc[stressed.positions["position_id"].isin(chosen), "par"].sum())}

    return Results(deal=deal, book=book, start=start, determination_date=dd, payment_date=pd_, items=items,
                   settlements=sett, checks=checks, breaks=breaks, daily=daily, planted=planted, tests=tests,
                   snapshots=snaps, interest=interest | {"coverage_amount": ica, "acb_start": acb_start, "acb_dd": acb_dd},
                   waterfall=result, waterfall_inputs=inputs, irr=irr, events=events, proposals=proposals,
                   stress=stress, settled_principal_low=(low["date"], float(low["expected"])))


def _last_day(year: int, month: int) -> dt.date:
    nxt = dt.date(year + month // 12, month % 12 + 1, 1)
    return nxt - dt.timedelta(days=1)
