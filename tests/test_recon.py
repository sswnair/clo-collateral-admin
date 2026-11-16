"""Each kind of break on a tiny made-up statement."""

import datetime as dt

import pandas as pd

from clo_admin.dates import calendars
from clo_admin.ledger import Item
from clo_admin.recon import exceptions_on, reconcile

DEAL, _ = calendars()
D = dt.date


def item(ref, amount, value_date, account="interest", known=D(2025, 1, 6), **kw):
    return Item(item_id=ref, ref=ref, account=account, value_date=value_date, known_date=known, amount=amount,
                kind=kw.pop("kind", "interest"), description=f"{ref} payment", **kw)


def statement(*rows):
    return pd.DataFrame([{"line_id": f"L{k}", "account": a, "value_date": d, "amount": x, "ref": ref, "narrative": n}
                         for k, (a, d, x, ref, n) in enumerate(rows)])


def kinds(day, items, st):
    return sorted((e.ref, e.account, e.category, round(e.amount, 2)) for e in exceptions_on(day, items, st))


def test_matched_and_timing():
    items = [item("N1", 1000.0, D(2025, 1, 31))]
    late = statement(("interest", D(2025, 2, 4), 1000.0, "N1", ""))
    assert kinds(D(2025, 1, 30), items, late) == []                     # not due yet
    assert kinds(D(2025, 1, 31), items, late) == [("N1", "interest", "timing", -1000.0)]
    assert kinds(D(2025, 2, 4), items, late) == []                       # arrived


def test_short_payment_and_overpayment():
    items = [item("N1", 1000.0, D(2025, 1, 31)), item("N2", 500.0, D(2025, 1, 31))]
    st = statement(("interest", D(2025, 1, 31), 990.0, "N1", ""), ("interest", D(2025, 1, 31), 510.0, "N2", ""))
    assert kinds(D(2025, 1, 31), items, st) == [("N1", "interest", "short payment", -10.0),
                                                ("N2", "interest", "overpayment", 10.0)]


def test_misallocation_shows_once_with_both_accounts():
    items = [item("R1", 150_000.0, D(2025, 1, 31), account="principal", kind="repayment")]
    st = statement(("interest", D(2025, 1, 31), 150_000.0, "R1", ""))
    found = exceptions_on(D(2025, 1, 31), items, st)
    assert len(found) == 1
    assert (found[0].category, found[0].account, found[0].other_account) == ("misallocation", "interest", "principal")


def test_duplicate_and_its_reversal():
    items = [item("N1", 2000.0, D(2025, 2, 28))]
    st = statement(("interest", D(2025, 2, 28), 2000.0, "N1", ""), ("interest", D(2025, 2, 28), 2000.0, "N1", ""),
                   ("interest", D(2025, 3, 5), -2000.0, "N1", "reversal"))
    assert kinds(D(2025, 2, 28), items, st) == [("N1", "interest", "duplicate", 2000.0)]
    assert kinds(D(2025, 3, 5), items, st) == []


def test_unidentified_until_the_notice_arrives():
    fee = item("N9", 7500.0, D(2025, 1, 29), known=D(2025, 1, 31), kind="fee")
    st = statement(("interest", D(2025, 1, 29), 7500.0, "N9", ""), ("interest", D(2025, 2, 12), 1875.0, "", "NO REF"))
    assert kinds(D(2025, 1, 30), [fee], st) == [("N9", "interest", "unidentified", 7500.0)]
    assert kinds(D(2025, 1, 31), [fee], st) == []
    assert kinds(D(2025, 2, 12), [fee], st)[0][2] == "unidentified"


def test_breaks_are_aged_in_deal_business_days_and_add_up():
    # Due Friday 31 January, paid Tuesday 4 February: Monday 3 February is a
    # Dublin holiday, so the break is one business day old when it clears.
    items = [item("N1", 1000.0, D(2025, 1, 31)), item("R1", 50.0, D(2025, 1, 31), account="principal")]
    st = statement(("interest", D(2025, 2, 4), 1000.0, "N1", ""), ("interest", D(2025, 1, 31), 50.0, "R1", ""))
    breaks, daily = reconcile(items, st, DEAL, D(2025, 1, 27), D(2025, 2, 7), {"interest": 100.0, "principal": 0.0})
    b = breaks.set_index("ref")
    assert b.loc["N1", "age"] == 1 and b.loc["N1", "status"] == "cleared"
    assert b.loc["R1", "category"] == "misallocation" and b.loc["R1", "status"] == "open"
    assert ((daily["difference"] - daily["break_total"]).abs() < 0.005).all()
