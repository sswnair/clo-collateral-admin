import datetime as dt

import pytest

from clo_admin.rates import Euribor, all_in_rate, cents, note_interest, parse_monthly

D = dt.date


def test_parse_ecb_file_in_decimals():
    text = "KEY,FREQ,TIME_PERIOD,OBS_VALUE\nFM.M,M,2025-01,2.7042727\nFM.M,M,2025-02,2.52495\n"
    assert parse_monthly(text) == {(2025, 1): 0.027042727, (2025, 2): 0.0252495}


def test_sample_rates_are_ecb_averages():
    eur = Euribor.sample()
    assert eur.month("3M", 2025, 1) == pytest.approx(0.027042727)
    assert eur.month("1M", 2025, 3) == pytest.approx(0.02401)
    # A loan fixing on 13 January takes the January average.
    assert eur.fixing("3M", D(2025, 1, 13)) == pytest.approx(0.027042727)


def test_average_weights_each_month_by_its_days():
    eur = Euribor.sample()
    # 6 Mar to 14 Mar: eight days, all in March.
    assert eur.average("1M", D(2025, 3, 6), D(2025, 3, 14)) == pytest.approx(0.02401)
    # 27 Jan to 3 Feb: five days of January, two of February.
    expected = (5 * eur.month("1M", 2025, 1) + 2 * eur.month("1M", 2025, 2)) / 7
    assert eur.average("1M", D(2025, 1, 27), D(2025, 2, 3)) == pytest.approx(expected)


def test_floor_applies_to_the_base_rate_only():
    assert all_in_rate(-0.005, 0.04, 0.0) == pytest.approx(0.04)
    assert all_in_rate(-0.005, 0.04, None) == pytest.approx(0.035)


def test_rounding_is_half_up_to_the_cent():
    assert cents(404728.125) == 404728.13
    assert cents(404728.12499999994) == 404728.13
    assert cents(343532.8125) == 343532.81


@pytest.mark.parametrize("cls, principal, margin, expected", [
    ("A", 183_000_000, 0.0180, 2_097_637.50),
    ("B", 30_000_000, 0.0315, 445_125.00),
    ("C", 19_125_000, 0.0440, 343_532.81),
    ("D", 17_250_000, 0.0660, 404_728.13),
    ("E", 17_625_000, 0.0761, 458_029.69),
    ("F", 6_000_000, 0.1032, 196_575.00),
])
def test_note_interest_matches_the_trustee_report(cls, principal, margin, expected):
    # EURIBOR 2.785% for 15 Jan to 15 Apr 2025 (90 days): the figures BNY paid.
    assert note_interest(principal, 0.02785, margin, D(2025, 1, 15), D(2025, 4, 15)) == expected
