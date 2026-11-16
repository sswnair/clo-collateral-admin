"""Checking agent notices against our own figures.

A facility agent sends a rate set notice when an interest period starts and a
payment notice before it pays. The collateral administrator recomputes both
from the loan's terms and its own records of margin changes, and flags any
difference before the cash arrives. When an agent's figure is off, the check
tries the usual causes: a margin the agent has not updated, and an
Actual/365 day count on a loan that pays Actual/360.
"""

from __future__ import annotations

import pandas as pd

from .dates import Calendar, long_date
from .ledger import commitment_fee
from .portfolio import Book, Period
from .rates import Euribor, cents

RATE_TOLERANCE = 5e-8
AMOUNT_TOLERANCE = 0.01


def _period(book: Book, position_id: str, start, end, cal: Calendar) -> Period:
    for p in book.periods(position_id, end, cal):
        if p.start == start and p.end == end:
            return p
    raise ValueError(f"{position_id} has no interest period from {start} to {end}")


def _margin_source(book: Book, position_id: str, day) -> str:
    """The notice behind the margin in force on day, for the explanation."""
    source = None
    for effective, margin, notice_id in book.margin_changes.get(position_id, []):
        if effective <= day:
            source = (effective, margin, notice_id)
    if source is None:
        return "the margin in the loan's terms"
    effective, margin, notice_id = source
    return f"{100 * margin:.2f}% from {long_date(effective)} in notice {notice_id}"


def check_notices(book: Book, euribor: Euribor, cal: Calendar) -> pd.DataFrame:
    """One row per figure checked in every rate set, interest and commitment
    fee notice."""
    rows = []
    for n in book.notices.itertuples():
        if n.kind not in ("rate_set", "interest", "commitment_fee"):
            continue
        pos = book.positions.loc[n.position_id]
        name = f"{pos['obligor']} {pos['facility']}"
        if n.kind == "commitment_fee":
            ours = cents(commitment_fee(book, n, cal))
            rows.append(_row(n, name, "fee", float(n.amount), ours, AMOUNT_TOLERANCE, ""))
            continue
        period = _period(book, n.position_id, n.period_start, n.period_end, cal)
        if n.kind == "rate_set":
            base = book.base_rate(n.position_id, period, euribor)
            margin = book.margin(n.position_id, period.start, known=n.notice_date)
            rate = book.rate(n.position_id, period, euribor, known=n.notice_date)
            why = ""
            if abs(float(n.margin) - margin) > RATE_TOLERANCE:
                why = (f"The agent used a margin of {100 * float(n.margin):.2f}%; our records have "
                       f"{_margin_source(book, n.position_id, period.start)}.")
            rows.append(_row(n, name, "base rate", float(n.base_rate), base, RATE_TOLERANCE, ""))
            rows.append(_row(n, name, "margin", float(n.margin), margin, RATE_TOLERANCE, why))
            rows.append(_row(n, name, "all-in rate", float(n.rate), rate, RATE_TOLERANCE, why))
        else:
            calc = book.interest(n.position_id, period, euribor, known=n.notice_date)
            ours = cents(calc["amount"])
            agent = float(n.amount)
            rows.append(_row(n, name, "interest", agent, ours, AMOUNT_TOLERANCE, explain_interest(book, n, calc, agent)))
    return pd.DataFrame(rows)


def explain_interest(book: Book, notice, calc: dict, agent: float) -> str:
    """Why an agent's interest figure differs from ours, if a usual cause fits."""
    ours = cents(calc["amount"])
    if abs(agent - ours) <= AMOUNT_TOLERANCE or calc["par_days"] is None:
        return ""
    if abs(agent - cents(calc["par_days"] * calc["rate"] / 365)) <= AMOUNT_TOLERANCE:
        return "The agent's amount is on an Actual/365 day count; the facility pays Actual/360."
    rate_notice = book.notices[(book.notices["kind"] == "rate_set") & (book.notices["position_id"] == notice.position_id)
                               & (book.notices["period_start"] == notice.period_start)]
    if len(rate_notice):
        agent_rate = float(rate_notice["rate"].iloc[0])
        if abs(agent - cents(calc["par_days"] * agent_rate / 360)) <= AMOUNT_TOLERANCE:
            margin = float(rate_notice["margin"].iloc[0])
            return (f"The agent's amount uses its rate set notice margin of {100 * margin:.2f}%; our records have "
                    f"{_margin_source(book, notice.position_id, notice.period_start)}.")
    return "Not explained by the margin or the day count."


def _row(n, name: str, field: str, agent: float, ours: float, tolerance: float, why: str) -> dict:
    ok = abs(agent - ours) <= tolerance
    return {
        "notice_id": n.notice_id, "notice_date": n.notice_date, "kind": n.kind, "position_id": n.position_id,
        "position": name, "field": field, "agent": agent, "ours": ours, "difference": agent - ours,
        "agrees": ok, "explanation": "" if ok else (why or "Not explained by the margin or the day count."),
    }
