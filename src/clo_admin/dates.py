"""Business days, the deal's payment calendar and day counts.

A Business Day for the deal is a day when T2 is open for euro payments and
banks settle payments in London and Dublin, never a Saturday or Sunday
(offering circular p.119). Loan agreements and LMA trades use London and T2
days for euro, so trade settlement and loan interest dates use that calendar.

Holidays come from data/deal/holidays.csv, which covers 2024 and 2025. Asking
about a date outside those years raises an error rather than guessing.
"""

from __future__ import annotations

import calendar as _cal
import csv
import datetime as dt
import pathlib

Date = dt.date

DEAL_CALENDARS = ("T2", "London", "Dublin")
LMA_CALENDARS = ("T2", "London")
HOLIDAYS_FILE = pathlib.Path(__file__).resolve().parents[2] / "data" / "deal" / "holidays.csv"


def to_date(value) -> Date:
    """A datetime.date from a date, a datetime, a pandas Timestamp or an ISO string."""
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    if hasattr(value, "date") and callable(value.date):
        return value.date()
    return dt.date.fromisoformat(str(value)[:10])


class Calendar:
    """Business days for a set of financial centers."""

    def __init__(self, holidays: dict[str, set[Date]], centers: tuple[str, ...], years: tuple[int, int]):
        missing = [c for c in centers if c not in holidays]
        if missing:
            raise ValueError(f"no holidays for {', '.join(missing)}")
        self.centers = centers
        self.years = years
        self.closed = set().union(*(holidays[c] for c in centers))

    def _check(self, day: Date) -> None:
        if not self.years[0] <= day.year <= self.years[1]:
            raise ValueError(f"{day} is outside the holiday calendar ({self.years[0]} to {self.years[1]})")

    def is_business_day(self, day: Date) -> bool:
        day = to_date(day)
        self._check(day)
        return day.weekday() < 5 and day not in self.closed

    def following(self, day: Date) -> Date:
        """The day itself if it is a business day, otherwise the next one."""
        day = to_date(day)
        while not self.is_business_day(day):
            day += dt.timedelta(days=1)
        return day

    def preceding(self, day: Date) -> Date:
        day = to_date(day)
        while not self.is_business_day(day):
            day -= dt.timedelta(days=1)
        return day

    def modified_following(self, day: Date) -> Date:
        """Following, unless that moves into the next month; then preceding."""
        day = to_date(day)
        nxt = self.following(day)
        return nxt if nxt.month == day.month else self.preceding(day)

    def add(self, day: Date, n: int) -> Date:
        """Move n business days from day (back if n is negative). Day itself
        need not be a business day: two business days after a Saturday is the
        Tuesday."""
        day = to_date(day)
        step = 1 if n >= 0 else -1
        for _ in range(abs(n)):
            day += dt.timedelta(days=step)
            while not self.is_business_day(day):
                day += dt.timedelta(days=step)
        return day

    def count(self, start: Date, end: Date) -> int:
        """Business days after start, up to and including end. This is the age
        convention for breaks: a payment due on a Friday and received on the
        next business day is one business day late."""
        start, end = to_date(start), to_date(end)
        n, day = 0, start
        while day < end:
            day += dt.timedelta(days=1)
            if self.is_business_day(day):
                n += 1
        return n

    def days(self, start: Date, end: Date) -> list[Date]:
        """Business days from start to end, both included."""
        start, end = to_date(start), to_date(end)
        out, day = [], start
        while day <= end:
            if self.is_business_day(day):
                out.append(day)
            day += dt.timedelta(days=1)
        return out


def read_holidays(path: pathlib.Path = HOLIDAYS_FILE) -> dict[str, set[Date]]:
    holidays: dict[str, set[Date]] = {}
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            holidays.setdefault(row["calendar"], set()).add(dt.date.fromisoformat(row["date"]))
    return holidays


def calendars(path: pathlib.Path = HOLIDAYS_FILE) -> tuple[Calendar, Calendar]:
    """The deal calendar (T2, London, Dublin) and the LMA calendar (T2, London)."""
    holidays = read_holidays(path)
    years = sorted({d.year for days in holidays.values() for d in days})
    span = (years[0], years[-1])
    return Calendar(holidays, DEAL_CALENDARS, span), Calendar(holidays, LMA_CALENDARS, span)


def long_date(day) -> str:
    """April 15, 2025."""
    day = to_date(day)
    return f"{day:%B} {day.day}, {day.year}"


def short_date(day) -> str:
    """Apr 15."""
    day = to_date(day)
    return f"{day:%b} {day.day}"


# ---------------------------------------------------------------------------
# The deal's dates

def payment_date(year: int, month: int, cal: Calendar, day: int = 15) -> Date:
    """A Payment Date: the 15th of January, April, July or October, moved to
    the next Business Day if needed (p.150)."""
    return cal.following(dt.date(year, month, day))


def determination_date(pay_date: Date, cal: Calendar, lag: int = 8) -> Date:
    """The eighth Business Day before a Payment Date, which ends its Due
    Period (pp.131-132)."""
    return cal.add(pay_date, -lag)


def due_period(pay_date: Date, previous_pay_date: Date, cal: Calendar, lag: int = 8) -> tuple[Date, Date]:
    """First and last day of the Due Period for a Payment Date: from the day
    after the eighth Business Day before the previous Payment Date to the
    eighth Business Day before this one, both included (p.132)."""
    start = determination_date(previous_pay_date, cal, lag) + dt.timedelta(days=1)
    return start, determination_date(pay_date, cal, lag)


def add_months(day: Date, months: int) -> Date:
    """Same day of the month, months later, kept inside a shorter month.
    Month-end dates stay at month end: 28 February plus one month is 28 March,
    so month-end schedules are built from their first date, not chained."""
    day = to_date(day)
    month0 = day.month - 1 + months
    year, month = day.year + month0 // 12, month0 % 12 + 1
    last = _cal.monthrange(year, month)[1]
    return dt.date(year, month, min(day.day, last))


def month_end(year: int, month: int) -> Date:
    return dt.date(year, month, _cal.monthrange(year, month)[1])


# ---------------------------------------------------------------------------
# Day counts

def act_360(start: Date, end: Date) -> float:
    """Actual days over 360: loan interest, the Notes, fees and the cap."""
    return (to_date(end) - to_date(start)).days / 360


def act_365(start: Date, end: Date) -> float:
    """Actual days over 365: the IRR convention in the IRR definition (p.144)."""
    return (to_date(end) - to_date(start)).days / 365


def days_30_360(start: Date, end: Date) -> int:
    """Days on a 360-day year of twelve 30-day months (bond basis): a 31st
    counts as the 30th, and an end on the 31st counts as the 30th when the
    start is on the 30th or 31st."""
    start, end = to_date(start), to_date(end)
    d1 = min(start.day, 30)
    d2 = end.day
    if d2 == 31 and d1 == 30:
        d2 = 30
    return 360 * (end.year - start.year) + 30 * (end.month - start.month) + (d2 - d1)


def thirty_360(start: Date, end: Date) -> float:
    """The 30/360 year fraction: fixed rate bonds and the fixed part of the
    Senior Expenses Cap (p.161)."""
    return days_30_360(start, end) / 360


def years_between(start: Date, end: Date) -> float:
    """Years for average lives, actual days over 365. The Average Life
    definition (p.291) does not name a basis."""
    return (to_date(end) - to_date(start)).days / 365
