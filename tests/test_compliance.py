"""The test formulas, checked by hand and against BNY's report for 3 April 2025."""

import datetime as dt

import pytest

from clo_admin import compliance as c
from conftest import positions, snapshot

D = dt.date
BALANCES = {"A": 183e6, "B": 30e6, "C": 19.125e6, "D": 17.25e6, "E": 17.625e6, "F": 6e6}


@pytest.mark.parametrize("classes, expected", [
    (["A", "B"], 1.4039), (["A", "B", "C"], 1.2882), (["A", "B", "C", "D"], 1.1991),
    (["A", "B", "C", "D", "E"], 1.1200), (["A", "B", "C", "D", "E", "F"], 1.0954),
])
def test_par_value_ratios_match_the_trustee_report(classes, expected):
    # ACPA of 299,032,503.90 on 3 April 2025 (APB 309,643,126.27 less a
    # Principal Account of -10,610,622.37 on a trade date basis).
    assert c.par_value_ratio(299_032_503.90, BALANCES, classes) == pytest.approx(expected, abs=5e-5)


def test_interest_coverage_ratios_match_the_trustee_report():
    note_interest = {"A": 2_097_637.50, "B": 445_125.00, "C": 343_532.81, "D": 404_728.13}
    # Interest Account 5,773,300.85 less clauses (A) to (H): 279,079.44.
    amount = 5_773_300.85 - (250 + 17_605.00 + 1_250 + 147_436.48 + 112_537.97)
    assert amount == pytest.approx(5_494_221.41, abs=0.02)
    assert c.interest_coverage_ratio(amount, note_interest, ["A", "B"]) == pytest.approx(2.1607, abs=5e-5)
    assert c.interest_coverage_ratio(amount, note_interest, ["A", "B", "C"]) == pytest.approx(1.9036, abs=5e-5)
    assert c.interest_coverage_ratio(amount, note_interest, ["A", "B", "C", "D"]) == pytest.approx(1.6695, abs=5e-5)


def test_moodys_matrix_gives_the_published_limits(deal):
    # Elected case: spread row 4.30%, diversity column 40. The matrix has 2,881
    # at 4.20% and 2,948 at 4.40%, so 2,914.5 between them. A recovery rate of
    # 45.1% adds (45.1 - 45) x 66 = 6.6 points: the published limit of 2,921.
    m = c.moodys_matrix(deal, wafs=0.0421, warr=0.451, warf=2885)
    assert m["matrix_warf"] == pytest.approx(2914.5)
    assert m["recovery_adjustment"] == pytest.approx(6.6)
    assert round(m["max_warf"]) == 2921
    # Minimum recovery: 45% - (2,914.5 - 2,885) / 70 / 100 = 44.58%.
    assert m["min_warr"] == pytest.approx(0.445786, abs=1e-6)


def test_fitch_matrix_gives_the_published_recovery_floor(deal):
    # Matrix A, WARF column 26: 62.70% at 4.20% and 61.20% at 4.40%.
    f = c.fitch_matrix(deal)
    assert f["max_warf"] == 26
    assert f["min_was"] == 0.043
    assert f["min_warr"] == pytest.approx(0.6195)


def test_spread_reproduces_the_trustee_report(deal):
    # Floating par 305,643,126.27 carrying 12,571,800.53 of funded spread, and
    # 4m of fixed rate bonds: 309,643,126.27 in all, 9,643,126.27 over the
    # 300m Target Par Amount.
    floating, fixed = 305_643_126.27, 4_000_000.00
    s = snapshot([{"par": floating, "margin": 12_571_800.53 / floating},
                  {"par": fixed, "rate_type": "fixed", "coupon": 0.0603, "margin": 0.0}])
    w = c.weighted_average_spread(s, deal)
    assert w["excess_funded_spread"] == pytest.approx(268_561.07, abs=0.01)
    assert w["wafs"] == pytest.approx(0.0421)
    assert w["coupon_adjustment"] == pytest.approx(0.0002, abs=1e-6)
    assert round(w["total"], 4) == 0.0423


def test_floor_above_euribor_adds_to_the_spread(deal):
    s = snapshot([{"par": 300e6, "margin": 0.04, "floor": 0.01, "base_rate": 0.002}])
    assert c.weighted_average_spread(s, deal)["funded_spread"] == pytest.approx(300e6 * 0.048)


def test_wal_limit_steps_down_each_full_quarter(deal):
    assert c.wal_limit(D(2025, 4, 3), deal) == 6.50    # eight full quarters since 29 March 2023
    assert c.wal_limit(D(2025, 3, 28), deal) == 6.75   # the eighth is not yet complete
    assert c.wal_limit(D(2025, 1, 31), deal) == 6.75


def test_warf_rounds_up_and_leaves_out_defaults(tables):
    p = positions({"par": 1e6, "moodys_dpr": "B2"}, {"par": 1e6, "moodys_dpr": "B3"},
                  {"par": 5e6, "moodys_dpr": "Ca", "defaulted": True})
    assert c.moodys_warf(p, tables) == 3105        # (2720 + 3490) / 2 = 3,105
    p = positions({"par": 2e6, "moodys_dpr": "B2"}, {"par": 1e6, "moodys_dpr": "B1"})
    assert c.moodys_warf(p, tables) == 2554        # 2,553.33 rounded up


def test_fitch_warf_rounds_down_and_counts_every_asset(tables):
    p = positions({"par": 1e6, "fitch_rating": "B"}, {"par": 2e6, "fitch_rating": "B-"})
    assert c.fitch_warf(p, tables) == pytest.approx(29.37)   # (23.671 + 2 x 32.221) / 3 = 29.371


def test_caa_excess_takes_the_lowest_priced_assets(deal):
    # Caa bucket 30m against 7.5% of 300m = 22.5m: an excess of 7.5m, made of
    # the 5m at 60 and 2.5m of the 10m at 80.
    s = snapshot([
        {"par": 270e6},
        {"par": 10e6, "moodys_rating": "Caa1", "moodys_dpr": "Caa1", "price": 0.80},
        {"par": 15e6, "moodys_rating": "Caa2", "moodys_dpr": "Caa2", "price": 0.90},
        {"par": 5e6, "moodys_rating": "Caa1", "moodys_dpr": "Caa1", "price": 0.60},
    ])
    e = c.caa_ccc_excess(s, deal)
    assert e["moodys_excess"] == pytest.approx(7.5e6)
    assert [(m[0], m[1]) for m in e["members"]] == [("P4", 5e6), ("P2", 2.5e6)]
    acpa = c.adjusted_collateral_principal_amount(s, deal)
    assert acpa["caa_ccc_adjustment"] == pytest.approx(5e6 * 0.40 + 2.5e6 * 0.20)
    assert acpa["total"] == pytest.approx(300e6 - 2.5e6)


def test_defaulted_obligation_counts_at_lower_collateral_value(deal):
    # Moody's value min(40%, 45%) = 40%, Fitch min(40%, 65%) = 40%; with a
    # price of 50 the Moody's recovery rate of 45% binds.
    s = snapshot([{"par": 290e6}, {"par": 10e6, "defaulted": True, "price": 0.50, "moodys_rr": 0.45, "fitch_rr": 0.65}],
                 cash=1e6)
    acpa = c.adjusted_collateral_principal_amount(s, deal)
    assert acpa["defaulted_value"] == pytest.approx(4.5e6)
    assert acpa["total"] == pytest.approx(290e6 + 1e6 + 4.5e6)
    # The Event of Default ratio takes the defaulted loan at par times price.
    eod = c.event_of_default_ratio(s, deal)
    assert eod["numerator"] == pytest.approx(290e6 + 5e6 + 1e6)


def test_discount_obligation_in_the_excess_counts_once(deal):
    # Bought at 75, now at 70, and the whole of it is in the Caa excess: the
    # lower of the two categories (70) applies, not 75 minus a haircut.
    s = snapshot([{"par": 92.5e6}, {"par": 15e6, "moodys_rating": "Caa1", "moodys_dpr": "Caa1", "price": 0.70,
                                     "discount": True, "purchase_price": 0.75}])
    acpa = c.adjusted_collateral_principal_amount(s, deal)
    excess = 15e6 - 0.075 * 107.5e6
    assert acpa["total"] == pytest.approx(92.5e6 + 15e6 * 0.75 - excess * 0.05)


def test_diversity_score_by_hand(tables):
    # Four obligors of 2m, 2m, 2m and 6m: the average is 3m, so the first
    # three count 0.667 each and the fourth 1. Two industries: units 1.333
    # (score 1.15) and 1.667 (score 1.35).
    p = positions({"par": 2e6, "moodys_industry": "X"}, {"par": 2e6, "moodys_industry": "X"},
                  {"par": 2e6, "moodys_industry": "Y"}, {"par": 6e6, "moodys_industry": "Y"})
    assert c.diversity_score(p, tables) == pytest.approx(1.15 + 1.35)


def test_profile_rounding(deal):
    # Largest obligor at 3.04% rounds down to 3.0% and passes the 3% limit.
    s = snapshot([{"par": 3.04e6}] + [{"par": 2.4e6}] * 40)
    s.positions.loc[1:, "par"] = (100e6 - 3.04e6) / 40
    s.positions["funded"] = s.positions["par"]
    rows = c.profile_tests(s, deal).set_index("measure")
    assert rows.loc["largest_obligor", "value"] == pytest.approx(0.030)
    assert bool(rows.loc["largest_obligor", "passed"])


def test_recovery_rate_averages_and_their_rounding():
    # Moody's: (2m x 45% + 1m x 50%) / 3m = 46.67%, to the nearest 0.1%: 46.7%.
    p = positions({"par": 2e6, "moodys_rr": 0.45}, {"par": 1e6, "moodys_rr": 0.50}, {"par": 5e6, "moodys_rr": 0.10, "defaulted": True})
    assert c.moodys_warr(p) == pytest.approx(0.467)
    # Fitch counts the defaulted loan and rounds up: (2m x 65% + 1m x 60% + 5m x 5%) / 8m = 26.875%, up to 26.9%.
    p = positions({"par": 2e6, "fitch_rr": 0.65}, {"par": 1e6, "fitch_rr": 0.60}, {"par": 5e6, "fitch_rr": 0.05, "defaulted": True})
    assert c.fitch_warr(p) == pytest.approx(0.269)


def test_weighted_average_life():
    p = positions({"par": 1e6, "average_life": 3.0}, {"par": 3e6, "average_life": 5.0}, {"par": 9e6, "average_life": 1.0, "defaulted": True})
    assert c.weighted_average_life(p) == pytest.approx(4.5)
