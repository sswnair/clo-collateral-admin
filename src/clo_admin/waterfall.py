"""The Payment Date waterfall (Condition 3(c), pp.171-179).

Interest Proceeds pay, in order: the Issuer's fee and taxes, the Trustee and
administrative expenses up to the Senior Expenses Cap, the senior management
fee, interest on the Notes from Class A down, and the cures for any coverage
test that fails. During the Reinvestment Period a failed Reinvestment Test
diverts up to half of what is left to the Principal Account. Expenses over the
cap, the subordinated management fee and, finally, the Subordinated Notes come
last. Principal Proceeds pay only what interest could not, and are otherwise
kept for reinvestment until the Reinvestment Period ends.

A cure redeems Notes in the Note Payment Sequence, Class A first, by the
smallest amount that makes the failed tests pass again. For a par value test
that has a closed form,

    redemption = senior Notes - ACPA / required ratio,

since paying down Notes from Interest Proceeds leaves the ACPA unchanged.
Interest coverage cures are solved numerically, with the Notes' interest
recalculated on the reduced balances.
"""

from __future__ import annotations

import dataclasses
import datetime as dt

import pandas as pd
from scipy.optimize import brentq

from .dates import act_365
from .terms import RATED, Deal


@dataclasses.dataclass
class Inputs:
    payment_date: dt.date
    in_reinvestment_period: bool
    interest_available: float
    principal_available: float
    issuer_fee: float
    taxes: float
    trustee_due: float
    admin_due: list[tuple[str, str, float]]        # (priority group, payee, amount)
    senior_expenses_cap: float                     # cap for the Due Period, carry-forward included
    expenses_paid_in_period: float
    expense_reserve_room: float                    # Ongoing Expense Reserve Ceiling less the balance
    senior_im_fee: float
    sub_im_fee: float
    note_balances: dict[str, float]
    note_interest: dict[str, float]
    note_rates: dict[str, float]                   # all-in rate on each class this period
    period_fraction: float                         # actual days / 360 of the Interest Period
    deferred_interest: dict[str, float]
    acpa: float
    interest_coverage_amount: float
    pv_required: dict[str, float]                  # 'A/B', 'C', ... 'F'
    ic_required: dict[str, float]
    reinvestment_level: float
    reinvestment_share: float
    sub_needed_for_threshold: float
    incentive_share: float


def sequential(balances: dict[str, float], amount: float, through: str) -> dict[str, float]:
    """Redemptions by class when amount is applied in the Note Payment
    Sequence (p.147): Class A until repaid, then B, and so on, stopping at the
    class tested."""
    classes = RATED[: RATED.index("B" if through == "A/B" else through) + 1]
    out, left = {}, amount
    for c in classes:
        take = min(balances[c], left)
        out[c] = take
        left -= take
    return out


def _after(balances: dict[str, float], redeemed: dict[str, float]) -> dict[str, float]:
    return {c: balances[c] - redeemed.get(c, 0.0) for c in balances}


def cure_amount(test: str, inp: Inputs, balances: dict[str, float], from_principal: bool = False,
                acpa: float | None = None) -> float:
    """The smallest redemption, in the Note Payment Sequence, after which the
    class's coverage tests pass. Class E has only a par value test; A/B, C and
    D have interest coverage tests as well. Paid from Principal Proceeds, a
    redemption also takes the cash out of the ACPA, so the par value cure is
    then (required x senior Notes - ACPA) / (required - 1)."""
    base_acpa = inp.acpa if acpa is None else acpa
    classes = ["A", "B"] if test == "A/B" else RATED[: RATED.index(test) + 1]
    pv_req = inp.pv_required.get(test)
    ic_req = inp.ic_required.get(test)

    def passes(x: float) -> bool:
        bal = _after(balances, sequential(balances, x, test))
        senior = sum(bal[c] for c in classes)
        if senior <= 0.005:
            return True
        numerator = base_acpa - x if from_principal else base_acpa
        ok = pv_req is None or numerator / senior >= pv_req - 1e-12
        if ic_req is not None:
            interest = sum(bal[c] * inp.note_rates[c] * inp.period_fraction for c in classes)
            ok = ok and inp.interest_coverage_amount / interest >= ic_req - 1e-12
        return ok

    if passes(0.0):
        return 0.0
    hi = sum(balances[c] for c in classes)
    lo = 0.0
    for _ in range(80):
        mid = (lo + hi) / 2
        if passes(mid):
            hi = mid
        else:
            lo = mid
    return round(hi + 0.005, 2)


def pv_cure_closed_form(acpa: float, senior_notes: float, required: float) -> float:
    """Par value cure from Interest Proceeds: senior Notes - ACPA / required."""
    return max(0.0, senior_notes - acpa / required)


def run(inp: Inputs, deal: Deal) -> dict:
    """Apply the Interest and Principal Priorities of Payments."""
    rows = []
    funds = inp.interest_available
    balances = dict(inp.note_balances)
    redeemed = {c: 0.0 for c in RATED}
    interest_paid = {c: 0.0 for c in RATED}
    deferred_now = {c: 0.0 for c in RATED}
    old_deferred = dict(inp.deferred_interest)
    cap_left = max(0.0, inp.senior_expenses_cap - inp.expenses_paid_in_period)
    paid_bc = 0.0
    trustee_left = inp.trustee_due
    admin_left = {(g, payee): amt for g, payee, amt in inp.admin_due}
    diverted = sub_paid = incentive = 0.0

    def record(priority, clause, item, due, paid, note=""):
        rows.append({"priority": priority, "clause": clause, "item": item, "due": due, "paid": paid, "unpaid": due - paid,
                     "funds_left": funds if priority == "interest" else pfunds, "note": note})

    def pay(clause, item, due, note=""):
        nonlocal funds
        paid = max(0.0, min(due, funds))
        funds -= paid
        record("interest", clause, item, due, paid, note)
        return paid

    def admin(clause, item, budget):
        """Pay administrative expenses up to budget, by the priority groups of
        the definition (p.114), pro rata inside a group."""
        nonlocal funds
        due = min(sum(admin_left.values()), budget)
        can, spent = min(due, funds), 0.0
        for group in sorted({g for g, _ in admin_left}):
            keys = [k for k in admin_left if k[0] == group]
            group_due = sum(admin_left[k] for k in keys)
            if group_due <= 0.005:
                continue
            take = min(group_due, can - spent)
            if take <= 0:
                break
            for k in keys:
                admin_left[k] -= admin_left[k] * take / group_due
            spent += take
        funds -= spent
        record("interest", clause, item, due, spent)
        return spent

    pfunds = inp.principal_available
    for step in deal.interest_steps.itertuples():
        a, cls, clause, item = step.action, step.cls, step.clause, step.item
        if a == "issuer_fee_and_taxes":
            pay(clause, item, inp.issuer_fee + inp.taxes)
        elif a == "trustee_capped":
            paid = pay(clause, item, min(trustee_left, cap_left))
            trustee_left -= paid
            cap_left -= paid
            paid_bc += paid
        elif a == "admin_capped":
            paid = admin(clause, item, cap_left)
            cap_left -= paid
            paid_bc += paid
        elif a == "expense_reserve":
            excess = max(0.0, inp.senior_expenses_cap - paid_bc - inp.expenses_paid_in_period)
            pay(clause, item, min(inp.expense_reserve_room, excess))
        elif a == "senior_im_fee":
            pay(clause, item, inp.senior_im_fee)
        elif a == "interest":
            due = inp.note_interest[cls]
            paid = pay(clause, item, due)
            interest_paid[cls] += paid
            if paid < due - 0.005 and deal.notes[cls].deferrable:
                deferred_now[cls] = due - paid
        elif a == "deferred_interest":
            due = old_deferred.get(cls, 0.0)
            old_deferred[cls] = due - pay(clause, item, due)
        elif a == "cure":
            if cls == "F" and inp.in_reinvestment_period:
                pay(clause, item, 0.0, "applies after the Reinvestment Period")
                continue
            live = _after(balances, redeemed)
            paid = pay(clause, item, cure_amount(cls, inp, live))
            for c, x in sequential(live, paid, cls).items():
                redeemed[c] += x
        elif a == "reinvestment_diversion":
            due = 0.0
            if inp.in_reinvestment_period:
                live = _after(balances, redeemed)
                senior = sum(live[c] for c in RATED)
                if inp.acpa / senior < inp.reinvestment_level - 1e-12:
                    due = min(inp.reinvestment_share * funds, inp.reinvestment_level * senior - inp.acpa)
            diverted = pay(clause, item, due, "to the Principal Account" if due else "")
        elif a == "trustee_uncapped":
            trustee_left -= pay(clause, item, trustee_left)
        elif a == "admin_uncapped":
            admin(clause, item, float("inf"))
        elif a == "sub_im_fee":
            pay(clause, item, inp.sub_im_fee)
        elif a == "sub_to_threshold":
            sub_paid += pay(clause, item, min(funds, inp.sub_needed_for_threshold))
        elif a == "incentive_split":
            if inp.sub_needed_for_threshold - sub_paid <= 0.005 and funds > 0.005:
                incentive = pay(clause, item + ": incentive fee", funds * inp.incentive_share)
                sub_paid += pay(clause, item + ": Subordinated Notes", funds)
            else:
                pay(clause, item, 0.0)
        else:
            pay(clause, item, 0.0)

    # Principal Proceeds pay only what interest could not, then are kept for
    # reinvestment during the Reinvestment Period.
    acpa_left = inp.acpa
    unpaid_senior = sum(r["unpaid"] for r in rows if r["clause"] in "A B C D E F G H I J".split())
    for step in deal.principal_steps.itertuples():
        due = 0.0
        if step.action == "shortfall" and step.cls == "A-J":
            due = unpaid_senior
        elif step.action == "cure" and not (step.cls == "F" and inp.in_reinvestment_period):
            due = cure_amount(step.cls, inp, _after(balances, redeemed), from_principal=True, acpa=acpa_left)
        elif step.action == "reinvest":
            record("principal", step.clause, step.item, pfunds, pfunds, "kept in the Principal Account")
            pfunds = 0.0
            continue
        paid = min(due, pfunds)
        pfunds -= paid
        if step.action == "cure" and paid > 0:
            for c, x in sequential(_after(balances, redeemed), paid, step.cls).items():
                redeemed[c] += x
            acpa_left -= paid
        record("principal", step.clause, step.item, due, paid)

    steps = pd.DataFrame(rows)
    notes = pd.DataFrame([{
        "class": c, "balance_before": inp.note_balances[c], "interest_due": inp.note_interest[c],
        "interest_paid": interest_paid[c], "deferred_interest": deferred_now[c] + old_deferred.get(c, 0.0),
        "principal_paid": redeemed[c], "balance_after": inp.note_balances[c] - redeemed[c] + deferred_now[c],
    } for c in RATED])
    return {"steps": steps, "notes": notes, "diverted": diverted, "sub_paid": sub_paid, "incentive_fee": incentive,
            "unspent": funds}


# ---------------------------------------------------------------------------
# The Subordinated Notes' IRR threshold

def xnpv(rate: float, flows: list[tuple[dt.date, float]]) -> float:
    """Net present value with Actual/365 year fractions from the first date."""
    d0 = flows[0][0]
    return sum(cf / (1 + rate) ** act_365(d0, d) for d, cf in flows)


def xirr(flows: list[tuple[dt.date, float]]) -> float:
    """The rate at which the flows' XNPV is zero (the IRR definition, p.144)."""
    return brentq(lambda r: xnpv(r, flows), -0.99, 10.0)


def threshold_shortfall(flows: list[tuple[dt.date, float]], pay_date: dt.date, irr: float) -> float:
    """What the Subordinated Notes still need on pay_date for their IRR to
    reach the threshold: the past flows' value at pay_date, compounded at the
    threshold rate, with the sign reversed."""
    d0 = flows[0][0]
    value_now = -xnpv(irr, flows) * (1 + irr) ** act_365(d0, pay_date)
    return max(0.0, value_now)
