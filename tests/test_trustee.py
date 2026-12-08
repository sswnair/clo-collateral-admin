"""Reading BNY's Payment Date Report and working its figures out again.

The rows below are made up, laid out the way pdfplumber pulls them out of
BNY's report: five assets of four obligors, EUR 12m in all. Every expected
value is worked by hand in the comments.
"""

import dataclasses
import json
import pathlib
import sys

import numpy as np
import pandas as pd
import pytest

from clo_admin import trustee as t

ASSET_I = [
    ["Alpha Bidco - Term Loan B", "LX000001", "Term Loan", "99.5000", "4,000,000.00", "4,000,000.00", "0.00",
     "Senior Secured", "15-Jan-2030"],
    ["Alpha Bidco - Unfunded Commitment", "LX000002", "Delayed Draw Loan", "99.5000", "1,000,000.00",
     "1,000,000.00", "1,000,000.00", "Senior Secured", "15-Jan-2030"],
    ["Beta Holdco - Facility B", "LX000003", "Term Loan", "98.0000", "3,000,000.00", "3,000,000.00", "0.00",
     "Senior Secured", "15-Jul-2029"],
    ["Gamma SA - Gamma SA 6.0 15Jan31", "XS0000000004", "", "101.0000", "2,000,000.00", "2,000,000.00", "0.00",
     "Senior Secured", "15-Jan-2031"],
    ["Delta GmbH - Term Loan", "LX000005", "Term Loan", "90.0000", "2,000,000.00", "2,000,000.00", "0.00",
     "Senior Secured", "15-Jan-2028"],
]
# Listed in another order, as BNY's tables sometimes are.
ASSET_II = [
    ["Beta Holdco - Facility B", "LX000003", "EUR", "3,000,000.00", "-", "Yes", "-", "First Lien", "4.28", "France"],
    ["Alpha Bidco - Term Loan B", "LX000001", "EUR", "4,000,000.00", "-", "-", "-", "First Lien", "4.79", "Germany"],
    ["Alpha Bidco - Unfunded Commitment", "LX000002", "EUR", "1,000,000.00", "-", "-", "-", "First Lien", "4.79",
     "Germany"],
    ["Delta GmbH - Term Loan", "LX000005", "EUR", "2,000,000.00", "-", "-", "-", "First Lien", "2.79", "Germany"],
    ["Gamma SA - Gamma SA 6.0 15Jan31", "XS0000000004", "EUR", "2,000,000.00", "-", "-", "-", "", "5.79", "France"],
]
RATINGS = [
    ["Alpha Bidco - Term Loan B", "LX000001", "4,000,000.00", "B2", "B2", "45.00", "High Tech Industries", "B",
     "65.00", "", "Technology Software"],
    ["Alpha Bidco - Unfunded Commitment", "LX000002", "1,000,000.00", "B2", "B2", "45.00", "High Tech Industries",
     "B", "65.00", "", "Technology Software"],
    ["Beta Holdco - Facility B", "LX000003", "3,000,000.00", "B3", "B3", "45.00", "Services: Business", "B-",
     "56.00", "RR3", "Business Services General"],
    ["Gamma SA - Gamma SA 6.0 15Jan31", "XS0000000004", "2,000,000.00", "***", "***", "***",
     "Chemicals, Plastics and Rubber", "B+", "60.00", "", "Chemicals"],
    ["Delta GmbH - Term Loan", "LX000005", "2,000,000.00", "Caa1", "Caa1", "30.00", "Services: Business", "***",
     "***", "***", "Business Services General"],
]
ACCRUALS = [
    ["Alpha Bidco - Term Loan B", "LX000001", "Quarterly", "2,500,000.00", "", "EURIBOR", "2.50000%", "0.00000%",
     "4.00000%", "-", "4.00000%", "6.50000%"],
    ["Alpha Bidco - Term Loan B", "LX000001", "Monthly", "1,500,000.00", "", "EURIBOR", "2.40000%", "0.00000%",
     "4.00000%", "-", "4.00000%", "6.40000%"],
    ["Alpha Bidco - Unfunded Commitment", "LX000002", "Quarterly", "1,000,000.00", "", "-", "0.00000%", "0.00000%",
     "0.00000%", "-", "0.00000%", "0.00000%"],
    ["Beta Holdco - Facility B", "LX000003", "Quarterly", "3,000,000.00", "", "EURIBOR", "2.60000%", "3.00000%",
     "3.50000%", "-", "3.50000%", "6.50000%"],
    ["Gamma SA - Gamma SA 6.0 15Jan31", "XS0000000004", "Semi-Annual", "2,000,000.00", "", "-", "6.00000%", "-", "-",
     "-", "-", "6.00000%"],
    ["Delta GmbH - Term Loan", "LX000005", "Quarterly", "2,000,000.00", "", "EURIBOR", "2.50000%", "0.00000%",
     "5.00000%", "-", "5.00000%", "7.50000%"],
]
HEADER = ["Description", "Security ID", "Loan Type", "Market", "Par/Quantity", "Principal", "Unfunded", "Security",
          "Maturity"]
FOOTER = "Made Up CLO as of 03-Apr-2025 Page {} of 60"
COMPLIANCE = "\n".join([
    "Compliance Tests",
    "Test Name Numerator Denominator Prior Outcome Outcome Requirement Result",
    "Par Value",
    "Class A/B Par Value Test 11,500,000.00 8,000,000.00 144.00% 143.75% >= 130.85% Passed",
    "Collateral Quality",
    "Moody's Minimum Diversity Test 3 3 >= 2 Passed",
    "Moody's Maximum Weighted Average Rating Factor Test 3,300 3,350 <= 3,400 Passed",
    "Moody's Minimum Weighted Average Recovery Rate Test 42.00% 42.00% >= 40.00% Passed",
    "Moody's Minimum Weighted Average Spread Test 4.40% 4.35% >= 4.30% Passed",
    "Fitch Maximum Weighted Average Rating Factor Test 25.00 25.42 <= 26.00 Passed",
    "Fitch Minimum Weighted Average Recovery Rate Test 61.30% 61.30% >= 62.00% Failed",
    "Weighted Average Life Test 4.60 4.50 <= 6.50 Passed",
    "Portfolio Profile",
    "(b) Senior Secured Loans 10,000,000.00 11,500,000.00 87.0% 87.0% >= 70.0% Passed",
    "(d)(i) Highest Single Obligor of Senior Secured Loans and Bonds, Unsecured Loans 5,000,000.00 11,500,000.00 "
    "43.5% 43.5% <= 3.0% Failed",
    "(w) Portfolio Assets issued by Obligors with original indebtedness >= 150m and < 250m 0.00 11,500,000.00 0.0% "
    "0.0% <= 5.0% Passed",
    "(m) Moody's Caa Obligations 2,000,000.00 11,500,000.00 17.4% 17.4% <= 7.5% Failed",
    FOOTER.format(5),
])
SPREAD = "\n".join([
    "Minimum Weighted Average Spread Test",
    "APB of Collateral Debt Obligations 12,000,000.00",
    "APB of Floating Rate Collateral Debt Obligations 10,000,000.00",
    "Aggregate Funded Spread 377,000.00",
    "Aggregate Unfunded Spread 0.00",
    "Aggregate Excess Funded Spread 27,850.00",
    "Weighted Average Spread 4.05%",
    "Plus the Excess Weighted Average Coupon 0.30%",
    "Weighted Average Spread + Excess Weighted Average Coupon 4.35%",
    FOOTER.format(25),
])
NOTES = "\n".join(["Notes Information", "EURIBOR for current Interest Accrual Period 2.78500%", FOOTER.format(1)])
SECRETS = ["Alpha", "Beta", "Gamma", "Delta", "LX00000", "XS0000000004", "Technology Software"]


def content(**changes):
    tables = {
        "Asset Information I": [HEADER] + ASSET_I,
        "Asset Information II": ASSET_II,
        "Ratings and Recovery Detail": RATINGS,
        "Interest Accrual Detail": ACCRUALS,
    }
    tables.update(changes)
    return tables, [NOTES, COMPLIANCE, SPREAD]


@pytest.fixture
def report():
    return t.from_content(*content())


@pytest.fixture
def small_deal(deal):
    # A Target Par Amount of EUR 11m, so EUR 1m of the 12m is above it.
    return dataclasses.replace(deal, terms={**deal.terms, "target_par": "11000000"})


@pytest.mark.parametrize("text, expected", [
    ("1,817,091.03", 1817091.03), ("4.23%", 4.23), ("(10,610,622.37)", -10610622.37), ("2,885", 2885.0),
])
def test_number_reads_figures_as_printed(text, expected):
    assert t.number(text) == pytest.approx(expected)


@pytest.mark.parametrize("text", ["", "-", "***", None])
def test_number_is_nan_for_blanks_and_masks(text):
    assert np.isnan(t.number(text))


@pytest.mark.parametrize("value, like, expected", [
    (0.04233819, "4.23%", "4.23%"),
    (49.9532, "50", "50"),
    (2890, "2,885", "2,890"),
    (309_643_126.27000004, "309,643,126.27", "309,643,126.27"),
    (2.5, "2", "3"),           # half up, not to even
    (0.125, "0.00", "0.13"),
    (0.642, "64.00%", "64.20%"),
])
def test_printed_matches_bny_layout(value, like, expected):
    assert t.printed(value, like) == expected


def test_published_tests_reads_every_layout():
    tests = t.published_tests(COMPLIANCE.split("\n")).set_index("test")
    assert len(tests) == 12
    pv = tests.loc["Class A/B Par Value Test"]
    assert (pv["numerator"], pv["denominator"], pv["outcome"], pv["requirement"]) == (
        "11,500,000.00", "8,000,000.00", "143.75%", "130.85%")
    # Quality lines have no numerator or denominator.
    warf = tests.loc["Moody's Maximum Weighted Average Rating Factor Test"]
    assert (warf["numerator"], warf["prior"], warf["outcome"], warf["sign"]) == ("", "3,300", "3,350", "<=")
    # A name with >= in it still splits at the last requirement.
    w = tests.loc["(w) Portfolio Assets issued by Obligors with original indebtedness >= 150m and < 250m"]
    assert (w["numerator"], w["requirement"], w["result"]) == ("0.00", "5.0%", "Passed")
    assert tests.loc["(m) Moody's Caa Obligations", "result"] == "Failed"


def test_published_figures_tell_the_two_spread_lines_apart():
    figures = t.published_figures((NOTES + "\n" + SPREAD).split("\n"))
    assert figures["weighted_average_floating_spread"] == "4.05%"
    assert figures["coupon_adjustment"] == "0.30%"
    assert figures["aggregate_principal_balance"] == "12,000,000.00"
    assert figures["note_euribor"] == "2.78500%"


def test_report_reads_deal_and_date_from_the_footer(report):
    assert report.deal == "Made Up CLO"
    assert report.determination_date.isoformat() == "2025-04-03"


def test_assets_join_across_tables_in_any_order(report):
    a = report.assets.set_index("obligor_id")
    assert len(report.assets) == 5                                 # the header row is not an asset
    assert a["par"].groupby(level=0).sum().to_dict() == {
        "alpha bidco": 5e6, "beta holdco": 3e6, "gamma sa": 2e6, "delta gmbh": 2e6}
    assert bool(a.loc["beta holdco", "cov_lite"]) and not bool(a.loc["delta gmbh", "cov_lite"])
    assert a.loc["beta holdco", "moodys_dpr"] == "B3" and a.loc["beta holdco", "fitch_rr"] == pytest.approx(0.56)
    assert not bool(a.loc["gamma sa", "loan"])                     # bonds have no loan type
    assert int(report.assets["delayed_draw"].sum()) == 1


def test_masked_values_become_nan(report):
    a = report.assets.set_index("obligor_id")
    assert pd.isna(a.loc["gamma sa", "moodys_dpr"]) and np.isnan(a.loc["gamma sa", "moodys_rr"])
    assert a.loc["gamma sa", "fitch_rating"] == "B+"
    assert np.isnan(a.loc["delta gmbh", "fitch_rr"])


def test_tables_that_list_different_assets_are_refused():
    with pytest.raises(ValueError, match="Ratings and Recovery Detail"):
        t.from_content(*content(**{"Ratings and Recovery Detail": RATINGS[:-1]}))


def test_a_rating_off_the_scale_is_refused():
    bad = [r[:] for r in RATINGS]
    bad[0][4] = "B2 *-"
    with pytest.raises(ValueError, match="not on the scale"):
        t.from_content(*content(**{"Ratings and Recovery Detail": bad}))


def test_accruals_must_add_up_to_the_assets():
    with pytest.raises(ValueError, match="does not add up"):
        t.from_content(*content(**{"Interest Accrual Detail": ACCRUALS[:-1]}))


def test_a_report_without_a_footer_is_refused():
    tables, pages = content()
    with pytest.raises(ValueError, match="footer"):
        t.from_content(tables, [p.replace("Made Up CLO as of", "Made Up CLO at") for p in pages])


def test_accruals_tell_bonds_from_undrawn_commitments(report):
    a = report.accruals
    assert a.loc[~a["floating"], "par"].sum() == 2e6               # the 6% bond
    assert a.loc[~a["floating"], "coupon"].iloc[0] == pytest.approx(0.06)
    assert a.loc[a["floating"], "par"].sum() == 10e6               # the undrawn 1m stays floating


def test_spread_by_hand(report, small_deal):
    s = t.weighted_average_spread(report, small_deal)
    # Funded: 2.5m x 4% + 1.5m x 4% + 1m x 0 + 3m x (3.5% + 3.0% floor - 2.6%) + 2m x 5%
    #       = 100,000 + 60,000 + 0 + 117,000 + 100,000 = 377,000
    assert s["funded_spread"] == pytest.approx(377_000)
    # Excess: 2.785% x (12m - 11m) = 27,850
    assert s["excess_funded_spread"] == pytest.approx(27_850)
    # WAFS: 404,850 / 10m = 4.0485%, rounded up to 4.05%
    assert s["wafs"] == pytest.approx(0.0405)
    # Coupon adjustment: (6.00% - 4.5%) x 2m / 10m = 0.30%; total 4.35%
    assert s["total"] == pytest.approx(0.0435)


def test_recompute_by_hand(report, small_deal, tables):
    v = t.recompute(report, small_deal, tables)
    # Moody's WARF over the 10m that show a rating: (5m x 2,720 + 3m x 3,490 + 2m x 4,770) / 10m = 3,361
    assert v["moodys_warf"] == (3361, 2e6)
    # Moody's WARR: (5m x 45% + 3m x 45% + 2m x 30%) / 10m = 42.0%
    assert v["moodys_warr"][0] == pytest.approx(0.42)
    # Fitch WARF: (5m x 23.671 + 3m x 32.221 + 2m x 19.627) / 10m = 25.4272, rounded down to 25.42
    assert v["fitch_warf"] == (pytest.approx(25.42), 2e6)
    # Fitch WARR: (5m x 65% + 3m x 56% + 2m x 60%) / 10m = 61.3%
    assert v["fitch_warr"][0] == pytest.approx(0.613)
    # Diversity: average obligor 3m; units 1, 1, 2/3, 2/3. High Tech 1.0 -> 1.00, Services: Business
    # 1 + 2/3 -> 1.35, Chemicals 2/3 -> 0.70; 3.05 in all.
    assert v["diversity"] == (pytest.approx(3.05), 0.0)
    # WAL: years to maturity 4.79 (5m), 4.28 (3m), 5.79 (2m), 2.79 (2m) -> 53.95 / 12 = 4.4958
    assert v["wal"][0] == pytest.approx(53.95 / 12)
    assert v["moodys_caa"] == (2e6, 2e6)                           # Delta is Caa1; Gamma's rating is masked
    assert v["fitch_ccc"] == (0.0, 2e6)
    assert v["senior_secured_loans"][0] == 10e6 and v["fixed_rate"][0] == 2e6 and v["delayed_draw"][0] == 1e6
    assert v["cov_lite"][0] == 3e6
    assert (v["largest_obligor"][0], v["fourth_obligor"][0], v["top10_obligors"][0]) == (5e6, 2e6, 12e6)
    # Fitch industries: Technology Software 5m, Business Services General 3m + 2m, Chemicals 2m
    assert (v["fitch_industry_1"][0], v["fitch_industry_2"][0], v["fitch_industry_top3"][0]) == (5e6, 5e6, 12e6)


def test_defaulted_assets_drop_out_of_the_averages(small_deal, tables):
    defaulted = [["Delta GmbH - Term Loan", "LX000005", "Caa1", "2,000,000.00"]]
    r = t.from_content(*content(**{"Defaulted Obligations": defaulted}))
    v = t.recompute(r, small_deal, tables)
    # Moody's WARF over Alpha and Beta: (5m x 2,720 + 3m x 3,490) / 8m = 3,008.75, rounded up to 3,009
    assert v["moodys_warf"][0] == 3009
    assert v["moodys_caa"][0] == 0.0


def test_check_sets_each_figure_next_to_bny(report, small_deal, tables):
    frame = t.check(report, small_deal, tables).set_index("measure")
    assert frame.loc["Aggregate Principal Balance", "recomputed"] == "12,000,000.00"
    assert bool(frame.loc["Aggregate Funded Spread", "agrees"])
    assert bool(frame.loc["Spread with the fixed coupon adjustment", "agrees"])
    # BNY printed 3,350 and the recomputed figure, without the masked bond, is 3,361.
    warf = frame.loc["Moody's WARF"]
    assert (warf["recomputed"], bool(warf["agrees"]), warf["masked_par"]) == ("3,361", False, 2e6)
    assert (warf["requirement"], warf["result"]) == ("<= 3,400", "Passed")
    assert (frame.loc["Fitch WARR", "result"], frame.loc["Fitch WARR", "bny_result"]) == ("Failed", "Failed")
    assert frame.loc["Diversity Score", "recomputed"] == "3"
    # Measures BNY prints no figure for are left out.
    assert "Cov-lite loans" not in frame.index


def test_outputs_hold_totals_only(report, small_deal, tables, tmp_path):
    frame = t.check(report, small_deal, tables)
    s = t.summary(report, frame, "made-up.pdf")
    assert (s["asset_lines"], s["obligors"], s["masked"]["moodys"], s["masked"]["fitch"]) == (
        5, 4, {"assets": 1, "par": 2e6}, {"assets": 1, "par": 2e6})
    assert s["figures"] == len(frame) and s["agree"] == int(frame["agrees"].sum())
    paths = t.write_outputs(frame, s, tmp_path)
    written = paths["csv"].read_text() + paths["json"].read_text() + t.describe(s)
    for secret in SECRETS:
        assert secret not in written
    assert json.loads(paths["json"].read_text())["deal"] == "Made Up CLO"


def test_reading_a_pdf_needs_pdfplumber(monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, "pdfplumber", None)
    with pytest.raises(RuntimeError, match=r"\.\[report\]"):
        t.read_report(tmp_path / "report.pdf")


REAL = pathlib.Path(__file__).resolve().parents[1] / "data" / "cache" / "trustee" / pathlib.PurePosixPath(t.REPORT_URL).name


@pytest.mark.skipif(not REAL.exists(), reason="BNY's report is not in data/cache/trustee")
def test_bnys_report_when_it_is_cached(deal, tables):
    pytest.importorskip("pdfplumber")
    r = t.read_report(REAL)
    frame = t.check(r, deal, tables)
    assert r.determination_date.isoformat() == "2025-04-03"
    assert t.printed(r.assets["par"].sum(), "0.00") == "309,643,126.27"
    differ = set(frame.loc[~frame["agrees"], "measure"])
    assert differ <= {"Moody's WARF", "Fitch WARF", "Fitch WARR"}   # the measures the masked ratings feed
    assert (frame["result"] == frame["bny_result"]).all()
