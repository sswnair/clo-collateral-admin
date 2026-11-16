import datetime as dt

import pytest

from clo_admin import waterfall as wf

D = dt.date
BAL = {"A": 183e6, "B": 30e6, "C": 19.125e6, "D": 17.25e6, "E": 17.625e6, "F": 6e6}
RATES = {"A": 0.04585, "B": 0.05935, "C": 0.07185, "D": 0.09385, "E": 0.10395, "F": 0.13105}


def inputs(**kw) -> wf.Inputs:
    base = dict(
        payment_date=D(2025, 4, 15), in_reinvestment_period=True, interest_available=5_000_000.0, principal_available=0.0,
        issuer_fee=250.0, taxes=0.0, trustee_due=1_000.0, admin_due=[("a", "admin", 50_000.0), ("b", "rating", 30_000.0)],
        senior_expenses_cap=60_000.0, expenses_paid_in_period=0.0, expense_reserve_room=0.0, senior_im_fee=100_000.0,
        sub_im_fee=250_000.0, note_balances=dict(BAL), note_interest={c: BAL[c] * RATES[c] / 4 for c in BAL},
        note_rates=dict(RATES), period_fraction=0.25, deferred_interest={c: 0.0 for c in BAL}, acpa=300e6,
        interest_coverage_amount=5e6, pv_required={"A/B": 1.3085, "C": 1.2174, "D": 1.1430, "E": 1.0786, "F": 1.0589},
        ic_required={"A/B": 1.20, "C": 1.10, "D": 1.05}, reinvestment_level=1.0589, reinvestment_share=0.5,
        sub_needed_for_threshold=20e6, incentive_share=0.2)
    base.update(kw)
    return wf.Inputs(**base)


def test_note_payment_sequence():
    assert wf.sequential(BAL, 190e6, "C") == {"A": 183e6, "B": 7e6, "C": 0.0}
    assert wf.sequential(BAL, 1e6, "A/B") == {"A": 1e6, "B": 0.0}


def test_par_value_cure_matches_the_closed_form(deal):
    # ACPA 285.5m: Class E needs 267m - 285.5m / 1.0786 = 2.305m of Class A
    # paid down. Class D, at 114.49% against 114.30%, needs nothing.
    inp = inputs(acpa=285.5e6)
    closed = wf.pv_cure_closed_form(285.5e6, 267e6, 1.0786)
    assert closed == pytest.approx(267e6 - 285.5e6 / 1.0786)
    assert wf.cure_amount("E", inp, BAL) == pytest.approx(closed, abs=0.02)
    assert wf.cure_amount("D", inp, BAL) == 0.0


def test_principal_cure_takes_cash_out_of_the_acpa():
    inp = inputs(acpa=285e6)
    need = wf.cure_amount("E", inp, BAL, from_principal=True)
    assert need == pytest.approx((1.0786 * 267e6 - 285e6) / 0.0786, abs=0.02)


def test_interest_coverage_cure_by_hand():
    # IC numerator 2.5m against Class A and B interest of 2,542,762.50 needs
    # 120%: pay down x of Class A so that 2.5m / ((183m - x) x 4.585% / 4 + 445,125) = 1.2.
    inp = inputs(interest_coverage_amount=2.5e6)
    x = wf.cure_amount("A/B", inp, BAL)
    target = (2.5e6 / 1.2 - 30e6 * 0.05935 / 4) / (0.04585 / 4)
    assert x == pytest.approx(183e6 - target, abs=0.02)


def test_expenses_stop_at_the_cap_and_resume_after_the_notes(deal):
    out = wf.run(inputs(), deal)
    s = out["steps"].set_index(["priority", "clause"])
    assert s.loc[("interest", "B"), "paid"] == 1_000.0
    assert s.loc[("interest", "C"), "paid"] == pytest.approx(59_000.0)      # cap 60,000 less the trustee
    assert s.loc[("interest", "AA"), "paid"] == pytest.approx(21_000.0)     # the rest, after the Notes
    # Group (a) is paid before group (b) inside the cap.
    paid_total = s.xs("interest")["paid"].sum()
    assert paid_total == pytest.approx(5_000_000.0)                           # everything is distributed


def test_payments_add_up_and_the_notes_are_paid(deal):
    out = wf.run(inputs(), deal)
    notes = out["notes"].set_index("class")
    assert (notes["interest_paid"] == notes["interest_due"]).all()
    assert notes["principal_paid"].sum() == 0.0
    assert out["sub_paid"] == pytest.approx(5_000_000 - out["steps"].loc[out["steps"]["clause"] != "GG", "paid"]
                                            .where(out["steps"]["priority"] == "interest", 0).sum())


def test_failed_reinvestment_test_diverts_what_cures_it(deal):
    # ACPA 288.9m: the Class E test passes (108.20%) but Class F's 105.82%
    # fails the 105.89% Reinvestment Test. Paying 1.0589 x 273m - 288.9m into
    # the Principal Account cures it, and that is less than half of what is left.
    out = wf.run(inputs(acpa=288.9e6), deal)
    s = out["steps"].set_index(["priority", "clause"])
    assert s.loc[("interest", "T"), "paid"] == 0.0
    need = 1.0589 * 273e6 - 288.9e6
    assert out["diverted"] == pytest.approx(need)
    assert s.loc[("interest", "Y"), "due"] == pytest.approx(need)


def test_diversion_is_capped_at_half_of_what_is_left(deal):
    inp = inputs(acpa=280e6, interest_available=4_500_000.0)
    out = wf.run(inp, deal)
    s = out["steps"].set_index(["priority", "clause"])
    left_before_y = s.loc[("interest", "X"), "funds_left"]
    assert out["diverted"] == pytest.approx(0.5 * left_before_y)


def test_unpaid_deferrable_interest_is_deferred(deal):
    inp = inputs(interest_available=3_800_000.0)
    out = wf.run(inp, deal)
    notes = out["notes"].set_index("class")
    assert notes.loc["F", "interest_paid"] < notes.loc["F", "interest_due"]
    assert notes.loc["F", "deferred_interest"] == pytest.approx(notes.loc["F", "interest_due"] - notes.loc["F", "interest_paid"])
    assert notes.loc["F", "balance_after"] == pytest.approx(6e6 + notes.loc["F", "deferred_interest"])


def test_irr_threshold_by_hand():
    # 100 invested a year ago (365 days), 5 paid back since: at 12% the notes
    # need 112 - 5 x 1.12^(0.5) at the end of the year.
    flows = [(D(2024, 1, 1), -100.0), (D(2024, 7, 1), 5.0)]
    pay = D(2024, 12, 31)
    need = wf.threshold_shortfall(flows, pay, 0.12)
    expected = 100 * 1.12 ** (365 / 365) - 5 * 1.12 ** ((pay - D(2024, 7, 1)).days / 365)
    assert need == pytest.approx(expected)
    assert wf.xirr(flows + [(pay, need)]) == pytest.approx(0.12)


def test_senior_expenses_cap_and_fees_by_hand(deal):
    from clo_admin.pipeline import senior_expenses_cap
    from clo_admin.portfolio import load_book

    book = load_book()
    cap = senior_expenses_cap(deal, book, D(2025, 1, 4), D(2025, 4, 3), 300e6)
    # 300,000 x 90/360 on 30/360, plus 0.025% x 300m x 90/360, plus the unused cap carried forward.
    assert cap["fixed"] == pytest.approx(75_000.0)
    assert cap["variable"] == pytest.approx(18_750.0)
    assert cap["carry_forward"] == pytest.approx(18_400 + 9_950 + 21_300)
    # Management fees: 0.15% and 0.35% a year of 300m for the 90-day Due Period.
    assert deal.number("senior_im_fee") * 300e6 * 90 / 360 == pytest.approx(112_500.0)
    assert deal.number("sub_im_fee") * 300e6 * 90 / 360 == pytest.approx(262_500.0)
