"""Daily cash reconciliation: the bank statement against the expected items.

Each business day, every statement line and every expected item known by
that day is grouped by its payment reference and account. Where the sums
agree, the reference is reconciled. Where they do not, the difference is a
break, and its shape says what kind:

    timing         an expected amount has not arrived (or not gone out) yet
    short payment  less arrived than expected, or more went out
    overpayment    more arrived than expected
    misallocation  the right amount landed in the wrong account
    duplicate      the same payment posted twice
    unidentified   cash with no reference our books know

A break lasts from the day it first appears until the day it no longer does.
Its age is the number of deal Business Days in between, or up to the report
date if it is still open. On every day, the breaks on an account add up to the
statement balance less the expected balance.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
from collections import defaultdict

import pandas as pd

from .dates import Calendar, long_date
from .ledger import Item

TOLERANCE = 0.005
ACCOUNT_NAMES = {"interest": "Interest Account", "principal": "Principal Account", "revolver": "Revolving Reserve Account"}


@dataclasses.dataclass
class Exception_:
    ref: str
    account: str
    category: str
    amount: float
    since: dt.date
    other_account: str | None = None


def _live(items: list[Item], day: dt.date) -> list[Item]:
    return [i for i in items if i.known_date <= day and i.value_date <= day and (i.canceled is None or i.canceled > day)]


def exceptions_on(day: dt.date, items: list[Item], statement: pd.DataFrame) -> list[Exception_]:
    """Every break open at the end of day."""
    expected: dict[str, dict[str, list[Item]]] = defaultdict(lambda: defaultdict(list))
    for i in _live(items, day):
        expected[i.ref][i.account].append(i)
    known_refs = {i.ref for i in items if i.known_date <= day}
    lines: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    for row in statement[statement["value_date"] <= day].itertuples():
        lines[row.ref][row.account].append(row)

    out: list[Exception_] = []
    for ref in sorted(set(expected) | set(lines)):
        if not ref or ref not in known_refs:
            for account, rows in lines[ref].items():
                for row in rows:
                    out.append(Exception_(ref or f"line {row.line_id}", account, "unidentified", row.amount, row.value_date))
            continue
        accounts = set(expected[ref]) | set(lines[ref])
        diffs = {a: sum(r.amount for r in lines[ref][a]) - sum(i.amount for i in expected[ref][a]) for a in accounts}
        diffs = {a: d for a, d in diffs.items() if abs(d) > TOLERANCE}
        if not diffs:
            continue
        # The right amount in the wrong account shows as +x in one and -x in another.
        if len(diffs) == 2:
            (a1, d1), (a2, d2) = diffs.items()
            if abs(d1 + d2) <= TOLERANCE:
                wrong, right = (a1, a2) if d1 > 0 else (a2, a1)
                since = min(r.value_date for r in lines[ref][wrong])
                out.append(Exception_(ref, wrong, "misallocation", abs(d1), since, other_account=right))
                continue
        for account, diff in diffs.items():
            exp = expected[ref][account]
            got = lines[ref][account]
            due = min((i.value_date for i in exp), default=None)
            amounts = [round(r.amount, 2) for r in got]
            repeated = [a for a in set(amounts) if amounts.count(a) > 1 and abs(a - diff) <= TOLERANCE]
            if not got:
                out.append(Exception_(ref, account, "timing", diff, due))
            elif not exp:
                out.append(Exception_(ref, account, "unidentified", diff, min(r.value_date for r in got)))
            elif repeated:
                since = sorted(r.value_date for r in got if abs(r.amount - repeated[0]) <= TOLERANCE)[-1]
                out.append(Exception_(ref, account, "duplicate", diff, since))
            else:
                # Signed from the Issuer's side: less cash than expected is a
                # short payment, whether too little came in or too much went out.
                out.append(Exception_(ref, account, "short payment" if diff < 0 else "overpayment", diff, due))
    return out


def reconcile(items: list[Item], statement: pd.DataFrame, cal: Calendar, start: dt.date, end: dt.date,
              opening: dict[str, float]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Run every business day from start to end. Returns the breaks (one row
    per break, open or cleared) and the daily balances by account."""
    days = cal.days(start, end)
    open_: dict[tuple, dict] = {}
    done: list[dict] = []
    daily = []
    for day in days:
        today = {(e.ref, e.account, e.category): e for e in exceptions_on(day, items, statement)}
        for key, e in today.items():
            if key in open_:
                open_[key]["amount"] = e.amount
            else:
                open_[key] = {"ref": e.ref, "account": e.account, "category": e.category, "amount": e.amount,
                              "since": e.since, "first_seen": day, "other_account": e.other_account}
        for key in [k for k in open_ if k not in today]:
            rec = open_.pop(key)
            rec["cleared"] = day
            done.append(rec)
        for account in ("interest", "principal", "revolver"):
            exp = opening.get(account, 0.0) + sum(i.amount for i in _live(items, day) if i.account == account)
            stm = opening.get(account, 0.0) + statement.loc[(statement["value_date"] <= day) & (statement["account"] == account), "amount"].sum()
            # A misallocation is +x where the money landed and -x where it belongs.
            breaks = sum(e.amount for e in today.values() if e.account == account) - sum(
                e.amount for e in today.values() if e.category == "misallocation" and e.other_account == account)
            daily.append({"date": day, "account": account, "expected": exp, "statement": stm, "difference": stm - exp,
                          "open_breaks": sum(1 for e in today.values() if e.account == account), "break_total": breaks})
    for rec in open_.values():
        rec["cleared"] = None
        done.append(rec)
    breaks = pd.DataFrame(done)
    if breaks.empty:
        return breaks, pd.DataFrame(daily)
    breaks["age"] = [cal.count(r.since, r.cleared or end) for r in breaks.itertuples()]
    breaks["status"] = ["cleared" if c is not None else "open" for c in breaks["cleared"]]
    breaks = breaks.sort_values(["since", "ref"]).reset_index(drop=True)
    breaks.insert(0, "break_id", [f"X{k + 1:02d}" for k in range(len(breaks))])
    return breaks, pd.DataFrame(daily)


def root_causes(breaks: pd.DataFrame, items: list[Item], statement: pd.DataFrame, checks: pd.DataFrame) -> list[str]:
    """A short explanation for each break, from what the books know."""
    by_ref: dict[str, list[Item]] = defaultdict(list)
    for i in items:
        by_ref[i.ref].append(i)
    out = []
    for b in breaks.itertuples():
        refs = by_ref.get(b.ref, [])
        what = next((i.description for i in refs if i.account == b.account), refs[0].description if refs else "")
        cleared = b.cleared
        if b.category == "timing":
            due = long_date(b.since)
            text = (f"{what}: due {due}, arrived {b.age} business day{'s' if b.age != 1 else ''} late."
                    if cleared is not None else f"{what}: due {due}, not received.")
        elif b.category == "short payment":
            text = f"{what}: " + _explain_short(b, refs, checks)
            if cleared is not None:
                text += f" The balance arrived on {long_date(cleared)}."
        elif b.category == "misallocation":
            text = (f"{what}: credited to the {ACCOUNT_NAMES[b.account]} instead of the "
                    f"{ACCOUNT_NAMES[b.other_account]}.")
            if cleared is not None:
                text += f" Moved on {long_date(cleared)}."
        elif b.category == "duplicate":
            text = f"{what}: posted twice by the account bank."
            if cleared is not None:
                text += f" Reversed on {long_date(cleared)}."
        elif b.category == "unidentified":
            if cleared is not None and refs:
                text = f"{what}: identified on {long_date(cleared)}, when the notice arrived."
            else:
                narrative = statement.loc[statement["ref"] == ("" if b.ref.startswith("line ") else b.ref), "narrative"]
                text = f"No notice, trade or invoice matches \"{narrative.iloc[0] if len(narrative) else b.ref}\". Held in suspense."
        else:
            text = f"{what}: more arrived than expected."
        out.append(text)
    return out


def _explain_short(b, refs: list[Item], checks: pd.DataFrame) -> str:
    shortfall = -b.amount
    for i in refs:
        settlement = i.calc.get("settlement") if i.calc else None
        if settlement is not None and abs(abs(settlement.net_to_buyer) - shortfall) <= 0.01:
            return (f"the settlement amount did not net the delayed compensation of {shortfall:,.2f} "
                    f"({settlement.delay_days} days from {long_date(settlement.delayed_settlement_date)}).")
    if not checks.empty:
        notes = checks[(checks["notice_id"] == b.ref) & ~checks["agrees"]]
        if len(notes):
            reason = notes["explanation"].iloc[0]
            return f"the agent paid its notice figure, {shortfall:,.2f} short. {reason}"
    return f"{shortfall:,.2f} short, not explained by the margin, the day count or delayed compensation. Query raised with the agent."
