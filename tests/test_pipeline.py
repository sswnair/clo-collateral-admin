"""A full run on the sample data."""

import re

import pytest

from clo_admin import pipeline
from clo_admin.rates import Euribor
from clo_admin.report import render, write_outputs


@pytest.fixture(scope="module")
def results():
    return pipeline.run(Euribor.sample())


def test_every_planted_break_is_found_and_nothing_else(results):
    assert (results.planted["found"] != "").all()
    assert len(results.breaks) == len(results.planted)
    assert list(results.planted["planted_status"]) == list(results.planted["found_status"])


def test_breaks_add_up_to_the_balance_difference_every_day(results):
    d = results.daily
    assert ((d["difference"] - d["break_total"]).abs() < 0.005).all()


def test_settled_principal_account_never_goes_below_zero(results):
    assert results.settled_principal_low[1] >= 0


def test_notice_checks_catch_both_agent_mistakes(results):
    wrong = results.checks[~results.checks["agrees"]]
    assert wrong["notice_id"].nunique() == 3
    assert wrong["explanation"].str.contains("Actual/365").any()
    assert wrong["explanation"].str.contains("3.50%").any()


def test_waterfall_spends_exactly_the_interest_available(results):
    steps = results.waterfall["steps"]
    paid = steps.loc[steps["priority"] == "interest", "paid"].sum()
    assert paid == pytest.approx(results.interest["available"], abs=0.01)
    notes = results.waterfall["notes"].set_index("class")
    assert notes.loc["A", "interest_paid"] == 2_097_637.50
    assert notes["principal_paid"].sum() == 0


def test_interest_coverage_amount(results):
    steps = results.waterfall["steps"]
    senior = steps.loc[(steps["priority"] == "interest") & steps["clause"].isin(list("ABCDEFGH")), "paid"].sum()
    expected = results.interest["available"] + results.interest["scheduled_receivable"] - senior
    assert results.interest["coverage_amount"] == pytest.approx(expected)


def test_tests_on_the_determination_date(results):
    t = results.tests[results.determination_date]
    assert t.coverage.loc[t.coverage["applies"], "passed"].all()
    failing = set(t.quality.loc[~t.quality["passed"], "test"]) | set(t.profile.loc[~t.profile["passed"], "test"])
    assert failing == {"Moody's Minimum Weighted Average Spread", "Fitch Minimum Weighted Average Spread"}


def test_event_effects_point_the_right_way(results):
    ev = results.events
    warf = "Moody's Maximum Weighted Average Rating Factor"
    assert ev.loc["Without the downgrade", warf] < ev.loc["As reported", warf]
    assert ev.loc["Without the downgrade", "moodys_caa"] < ev.loc["As reported", "moodys_caa"]
    assert ev.loc["Without the downgrade", "Class E Par Value"] == ev.loc["As reported", "Class E Par Value"]
    assert ev.loc["Without the default", "ACPA"] - ev.loc["As reported", "ACPA"] == pytest.approx(2e6 * (1 - 0.41))


def test_proposals(results):
    assert not results.proposals["1"]["allowed"]
    assert results.proposals["2"]["allowed"]


def test_stress_fails_class_e_and_pays_down_class_a(results):
    st = results.stress
    cov = st["tests"].coverage.set_index("test")
    assert not cov.loc["Class E Par Value", "passed"] and cov.loc["Class D Par Value", "passed"]
    notes = st["waterfall"]["notes"].set_index("class")
    assert notes.loc["A", "principal_paid"] > 0
    assert notes.loc["F", "deferred_interest"] > 0
    assert st["waterfall"]["sub_paid"] == 0


def test_report_is_written_in_plain_text(results, tmp_path):
    path = write_outputs(results, tmp_path)
    text = path.read_text()
    assert "\u2014" not in text and "\u2013" not in text      # no em or en dashes
    for name in ("breaks.csv", "coverage_tests.csv", "waterfall.csv", "notice_checks.csv", "event_effects.csv"):
        assert (tmp_path / name).exists()
    assert re.search(r"10 of 10", render(results))
