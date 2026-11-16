import pytest

from clo_admin import ratings as rt


def test_notches_and_buckets():
    assert rt.notch("B3", 2, rt.MOODYS) == "Caa2"
    assert rt.notch("B-", 1, rt.FITCH) == "CCC+"
    assert rt.moodys_notches_above("B2", "B3") == 1
    assert rt.is_moodys_caa("Caa1") and not rt.is_moodys_caa("B3")
    assert rt.is_fitch_ccc("CCC+") and not rt.is_fitch_ccc("B-")
    assert rt.is_moodys_default_rating("Ca") and rt.is_fitch_default_rating("C")


@pytest.mark.parametrize("facility, dpr, asset, expected", [
    ("B2", "B2", "senior_secured_loan", 0.45),     # same rating
    ("B2", "B3", "senior_secured_loan", 0.50),     # one notch above
    ("Ba3", "B3", "senior_secured_loan", 0.60),    # three above, capped at +2
    ("Caa1", "B3", "senior_secured_loan", 0.40),   # one below
    ("Caa3", "B3", "senior_secured_loan", 0.20),   # three below
    ("B2", "B2", "senior_secured_bond", 0.35),
])
def test_moodys_recovery_rates(tables, facility, dpr, asset, expected):
    assert rt.moodys_recovery_rate(tables, asset, facility, dpr) == expected


def test_fitch_recovery_rates(tables):
    assert rt.fitch_recovery_rate(tables, "senior_secured_loan", "RR2", "France") == 0.80
    assert rt.fitch_recovery_rate(tables, "senior_secured_loan", "", "France") == 0.65
    assert rt.fitch_recovery_rate(tables, "senior_secured_bond", "", "Germany") == 0.60
    assert rt.fitch_recovery_rate(tables, "senior_secured_loan", "", "United States") == 0.75
    assert rt.fitch_recovery_rate(tables, "senior_secured_loan", "", "Greece") == 0.30


def test_rating_factors(tables):
    assert tables.moodys_factor["B2"] == 2720 and tables.moodys_factor["Caa1"] == 4770
    assert tables.fitch_factor["B"] == 23.671 and tables.fitch_factor["CCC"] == 50.0
