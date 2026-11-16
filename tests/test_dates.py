import datetime as dt

import pytest

from clo_admin.dates import (act_360, add_months, calendars, days_30_360, determination_date, due_period,
                             payment_date, thirty_360)

DEAL, LMA = calendars()
D = dt.date


def test_determination_date_is_eighth_business_day_before_payment():
    # 15 Apr 2025 is a Tuesday: back 8 business days lands on Thursday 3 Apr.
    assert determination_date(D(2025, 4, 15), DEAL) == D(2025, 4, 3)
    # 15 Jan 2025: back over the weekend of 11-12 Jan to Friday 3 Jan.
    assert determination_date(D(2025, 1, 15), DEAL) == D(2025, 1, 3)


def test_due_period_for_april_2025():
    assert due_period(D(2025, 4, 15), D(2025, 1, 15), DEAL) == (D(2025, 1, 4), D(2025, 4, 3))
    start, end = due_period(D(2025, 4, 15), D(2025, 1, 15), DEAL)
    assert (end - start).days + 1 == 90


def test_dublin_holidays_are_not_deal_business_days():
    assert not DEAL.is_business_day(D(2025, 2, 3))   # Saint Brigid's Day
    assert not DEAL.is_business_day(D(2025, 3, 17))  # Saint Patrick's Day
    assert LMA.is_business_day(D(2025, 2, 3))        # London and T2 are open
    # A payment due Friday 31 January that arrives on Tuesday 4 February is one
    # deal Business Day late, because Monday is a Dublin holiday.
    assert DEAL.count(D(2025, 1, 31), D(2025, 2, 4)) == 1


def test_add_and_rolls():
    assert LMA.add(D(2025, 1, 6), 10) == D(2025, 1, 20)
    assert LMA.following(D(2025, 3, 15)) == D(2025, 3, 17)
    assert LMA.modified_following(D(2025, 5, 31)) == D(2025, 5, 30)
    assert payment_date(2025, 4, DEAL) == D(2025, 4, 15)


def test_calendar_refuses_dates_it_has_no_holidays_for():
    with pytest.raises(ValueError):
        DEAL.is_business_day(D(2027, 10, 5))


def test_day_counts():
    assert act_360(D(2025, 1, 15), D(2025, 4, 15)) == 90 / 360
    # 30/360 from 15 Sep 2024 to 6 Feb 2025: 360 - 210 - 9 = 141 days.
    assert days_30_360(D(2024, 9, 15), D(2025, 2, 6)) == 141
    # The Due Period 4 Jan to 3 Apr, both included, is 90 days on 30/360.
    assert thirty_360(D(2025, 1, 4), D(2025, 4, 4)) == 0.25
    assert days_30_360(D(2025, 1, 31), D(2025, 3, 31)) == 60


def test_add_months_keeps_short_months():
    assert add_months(D(2025, 1, 31), 1) == D(2025, 2, 28)
    assert add_months(D(2024, 11, 30), 3) == D(2025, 2, 28)
