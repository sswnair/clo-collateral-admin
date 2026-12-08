"""EURIBOR from the European Central Bank, and the interest built on it.

This is the only module that touches the network; trustee.py downloads BNY's
report through fetch() below. The ECB publishes monthly averages of the daily
EURIBOR fixings (series FM.M.U2.EUR.RT.MM.EURIBOR1MD_.HSTA and
EURIBOR3MD_.HSTA). Daily fixings are licensed by EMMI, so a loan's rate
for an interest period uses the monthly average for the month in which its
rate was fixed. The Notes use the fixing in the trustee's report.

Downloads are saved exactly as the ECB sends them in data/cache/ecb/ and read
from there on later runs. data/sample/ holds the 2024 and 2025 rows of both
series, for runs without a network.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import pathlib
import ssl
import urllib.request
from decimal import ROUND_HALF_UP, Decimal

from .dates import Calendar, act_360, to_date

ECB_URL = "https://data-api.ecb.europa.eu/service/data/FM/M.U2.EUR.RT.MM.{series}.HSTA?format=csvdata"
SERIES = {"1M": "EURIBOR1MD_", "3M": "EURIBOR3MD_"}
ROOT = pathlib.Path(__file__).resolve().parents[2]
DEFAULT_CACHE = pathlib.Path("data/cache")
SAMPLE_DIR = ROOT / "data" / "sample"
SAMPLE_FILES = {"1M": "euribor_1m.csv", "3M": "euribor_3m.csv"}
USER_AGENT = "clo-collateral-admin/0.1"


def _ssl_context() -> ssl.SSLContext:
    """Python from python.org on macOS has no root certificates until its
    Install Certificates script runs, so use certifi's bundle when present."""
    try:
        import certifi
    except ImportError:
        return ssl.create_default_context()
    return ssl.create_default_context(cafile=certifi.where())


def fetch(url: str, path: pathlib.Path, refresh: bool = False, accept: str = "text/csv") -> bytes:
    """The bytes at url, saved to path the first time and read from there after."""
    if path.exists() and not refresh:
        return path.read_bytes()
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept})
    with urllib.request.urlopen(request, timeout=60, context=_ssl_context()) as response:
        body = response.read()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)
    return body


def cache_path(cache: pathlib.Path, tenor: str) -> pathlib.Path:
    return pathlib.Path(cache) / "ecb" / f"{SERIES[tenor]}.csv"


def download(cache: pathlib.Path = DEFAULT_CACHE, refresh: bool = False, log=print) -> dict[str, pathlib.Path]:
    """Both EURIBOR series into the cache. Returns the file for each tenor."""
    paths = {}
    for tenor, series in SERIES.items():
        path = cache_path(cache, tenor)
        text = fetch(ECB_URL.format(series=series), path, refresh).decode("utf-8")
        months = parse_monthly(text)
        first, last = min(months), max(months)
        log(f"EURIBOR {tenor}: {len(months)} months, {first[0]}-{first[1]:02d} to {last[0]}-{last[1]:02d}")
        paths[tenor] = path
    return paths


def parse_monthly(text: str) -> dict[tuple[int, int], float]:
    """(year, month) -> rate as a decimal, from an ECB csvdata file. The ECB
    quotes percentages: 2.7042727 becomes 0.027042727."""
    out = {}
    for row in csv.DictReader(io.StringIO(text)):
        period, value = row.get("TIME_PERIOD", ""), row.get("OBS_VALUE", "")
        if len(period) == 7 and value not in ("", "NaN"):
            out[(int(period[:4]), int(period[5:7]))] = float(Decimal(value) / 100)
    if not out:
        raise ValueError("no monthly EURIBOR values in the file")
    return out


class Euribor:
    """Monthly averages of EURIBOR by tenor."""

    def __init__(self, monthly: dict[str, dict[tuple[int, int], float]]):
        self.monthly = monthly

    @classmethod
    def from_files(cls, files: dict[str, pathlib.Path]) -> "Euribor":
        return cls({tenor: parse_monthly(pathlib.Path(p).read_text()) for tenor, p in files.items()})

    @classmethod
    def sample(cls) -> "Euribor":
        return cls.from_files({t: SAMPLE_DIR / f for t, f in SAMPLE_FILES.items()})

    @classmethod
    def cached(cls, cache: pathlib.Path = DEFAULT_CACHE, refresh: bool = False, log=print) -> "Euribor":
        return cls.from_files(download(cache, refresh, log))

    def month(self, tenor: str, year: int, month: int) -> float:
        try:
            return self.monthly[tenor][(year, month)]
        except KeyError:
            raise ValueError(f"no {tenor} EURIBOR for {year}-{month:02d}") from None

    def fixing(self, tenor: str, fixing_date) -> float:
        """The rate a loan fixes on fixing_date: the ECB's average for that month."""
        day = to_date(fixing_date)
        return self.month(tenor, day.year, day.month)

    def average(self, tenor: str, start, end) -> float:
        """Average over the days from start (included) to end (excluded),
        each month's average weighted by its days in the period. Used for the
        LMA cost of carry, which averages one-month EURIBOR over the delay."""
        start, end = to_date(start), to_date(end)
        if end <= start:
            return 0.0
        total, day = 0.0, start
        while day < end:
            total += self.month(tenor, day.year, day.month)
            day += dt.timedelta(days=1)
        return total / (end - start).days


def loan_fixing_date(period_start, cal: Calendar, lag: int = 2) -> dt.date:
    """EURIBOR is fixed two T2 days before the interest period starts."""
    return cal.add(to_date(period_start), -lag)


def all_in_rate(base: float, margin: float, floor: float | None = 0.0) -> float:
    """Base rate floored, plus the margin. A floor of None means no floor."""
    if floor is not None:
        base = max(base, floor)
    return base + margin


def cents(amount: float) -> float:
    """Round to the nearest cent, half a cent up, as the Conditions round
    interest on the Notes (p.207). The amount is first taken to six decimal
    places so that binary noise (404,728.12499999994 for 404,728.125) does not
    decide the rounding."""
    return float(Decimal(f"{amount:.6f}").quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def note_interest(principal: float, euribor: float, margin: float, start, end, floor: float = 0.0) -> float:
    """Interest on a class of Notes for one Interest Period:

        principal x (max(EURIBOR, floor) + margin) x actual days / 360

    rounded to the cent (Condition 6(e), pp.206-207). EURIBOR on the Rated
    Notes is floored at zero (p.1)."""
    return cents(principal * all_in_rate(euribor, margin, floor) * act_360(start, end))
