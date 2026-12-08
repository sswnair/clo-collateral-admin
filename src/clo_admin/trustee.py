"""BNY's Payment Date Report for the deal, read at run time, and its figures
worked out again from the report's own asset tables.

The rest of the project runs on a made-up book. This module reads the real
portfolio from the report BNY filed with Euronext Dublin, works out the
collateral measures with the formulas in compliance.py, and sets each one next
to the figure BNY printed. Only totals leave the module: the outputs carry no
asset name, identifier, rating or price.

What the report gives (Payment Date Report for 15 April 2025, Determination
Date 3 April 2025)
    Asset Information I and II   each asset's principal balance, loan type,
                                 unfunded amount, maturity, currency and
                                 cov-lite flag
    Ratings and Recovery Detail  Moody's rating, default probability rating,
                                 recovery rate and industry; Fitch rating,
                                 recovery rate and industry
    Interest Accrual Detail      each loan contract's balance, base rate, floor
                                 and margin, and each bond's coupon
    Compliance Tests and the     BNY's own figure for every test
    spread test page

Masked values
    The public report prints "***" where a rating is a confidential credit
    estimate or private rating. A measure that needs the masked value is worked
    out over the assets that show one, and the output gives the par left out.
    BNY's figure includes those assets, so the two can differ.

Agreement
    BNY prints each figure to a set number of decimals (2,885; 45.10%; 24.78).
    A recomputed figure agrees when it rounds, half up, to the printed value.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import json
import pathlib
import re
import urllib.parse
from decimal import ROUND_HALF_UP, Decimal

import numpy as np
import pandas as pd

from . import compliance as C
from .ratings import FITCH, MOODYS, Tables, is_fitch_ccc, is_moodys_caa
from .terms import Deal

REPORT_URL = ("https://ise-prodnr-eu-west-1-data-integration.s3-eu-west-1.amazonaws.com/"
              "202506/d9ecad75-5dbd-4855-a272-9f461c4d2438.pdf")
MASK = "***"
SECURITY_ID = re.compile(r"^[A-Z]{2}[A-Z0-9]{5,}$")
TABLES = {
    "Asset Information I": ["description", "security_id", "loan_type", "price", "par_quantity", "principal",
                            "unfunded", "security_level", "maturity"],
    "Asset Information II": ["description", "security_id", "currency", "principal", "dip", "cov_lite", "pik",
                             "lien", "average_life", "country"],
    "Ratings and Recovery Detail": ["description", "security_id", "principal", "moodys_rating", "moodys_dpr",
                                    "moodys_rr", "moodys_industry", "fitch_rating", "fitch_rr",
                                    "fitch_recovery_rating", "fitch_industry"],
    "Interest Accrual Detail": ["description", "security_id", "frequency", "principal", "blank", "base_index",
                                "index_rate", "floor", "spread", "credit_spread_adjustment", "effective_spread",
                                "all_in_rate"],
}
DEFAULTED = "Defaulted Obligations"
COMPLIANCE = "Compliance Tests"
FIGURES = {
    "aggregate_principal_balance": "APB of Collateral Debt Obligations",
    "floating_principal_balance": "APB of Floating Rate Collateral Debt Obligations",
    "funded_spread": "Aggregate Funded Spread",
    "unfunded_spread": "Aggregate Unfunded Spread",
    "excess_funded_spread": "Aggregate Excess Funded Spread",
    "weighted_average_floating_spread": "Weighted Average Spread",
    "coupon_adjustment": "Plus the Excess Weighted Average Coupon",
    "note_euribor": "EURIBOR for current Interest Accrual Period",
}
FOOTER = re.compile(r"^(?P<deal>.+?) as of (?P<date>\d{2}-[A-Za-z]{3}-\d{4}) Page \d+ of \d+$")
TEST_LINE = re.compile(
    r"^(?P<test>.+?)"
    r"(?:\s+(?P<numerator>\(?[\d,]+\.\d{2}\)?)\s+(?P<denominator>\(?[\d,]+\.\d{2}\)?))?"
    r"\s+(?P<prior>[\d,.]+%?)\s+(?P<outcome>[\d,.]+%?)\s+(?P<sign>>=|<=)\s+(?P<requirement>[\d,.]+%?)"
    r"\s+(?P<result>Passed|Failed)$"
)

# key, group, measure, where BNY prints it: ("figure", key) or (column, pattern for the test's name)
MEASURES = [
    ("aggregate_principal_balance", "Portfolio", "Aggregate Principal Balance", ("figure", "aggregate_principal_balance")),
    ("senior_secured_loans", "Portfolio", "Senior secured loans", ("numerator", r"\(b\) Senior Secured Loans")),
    ("fixed_rate", "Portfolio", "Fixed rate assets", ("numerator", r"\(o\) Fixed Rate")),
    ("delayed_draw", "Portfolio", "Delayed drawdown loans, drawn and undrawn", ("numerator", r"\(k\) Unfunded")),
    ("cov_lite", "Portfolio", "Cov-lite loans", ("numerator", r"\(u\) Cov-Lite")),
    ("largest_obligor", "Concentration", "Largest obligor", ("numerator", r"\(d\)\(i\) Highest Single Obligor")),
    ("fourth_obligor", "Concentration", "Fourth largest obligor", ("numerator", r"\(d\)\(ii\) 4th Highest")),
    ("top10_obligors", "Concentration", "Ten largest obligors", ("numerator", r"Top 10 Obligors")),
    ("fitch_industry_1", "Concentration", "Largest Fitch industry", ("numerator", r"\(t\)\(i\) Highest")),
    ("fitch_industry_2", "Concentration", "Second largest Fitch industry", ("numerator", r"\(t\)\(ii\) Second")),
    ("fitch_industry_top3", "Concentration", "Three largest Fitch industries", ("numerator", r"\(t\)\(iii\) Top 3")),
    ("moodys_caa", "Concentration", "Moody's Caa obligations", ("numerator", r"\(m\) Moody's Caa")),
    ("fitch_ccc", "Concentration", "Fitch CCC obligations", ("numerator", r"\(l\) Fitch CCC")),
    ("funded_spread", "Spread", "Aggregate Funded Spread", ("figure", "funded_spread")),
    ("excess_funded_spread", "Spread", "Aggregate Excess Funded Spread", ("figure", "excess_funded_spread")),
    ("weighted_average_floating_spread", "Spread", "Weighted Average Floating Spread",
     ("figure", "weighted_average_floating_spread")),
    ("weighted_average_spread", "Quality test", "Spread with the fixed coupon adjustment",
     ("outcome", r"Moody's Minimum Weighted Average Spread")),
    ("moodys_warf", "Quality test", "Moody's WARF", ("outcome", r"Moody's Maximum Weighted Average Rating Factor")),
    ("moodys_warr", "Quality test", "Moody's WARR", ("outcome", r"Moody's Minimum Weighted Average Recovery")),
    ("fitch_warf", "Quality test", "Fitch WARF", ("outcome", r"Fitch Maximum Weighted Average Rating Factor")),
    ("fitch_warr", "Quality test", "Fitch WARR", ("outcome", r"Fitch Minimum Weighted Average Recovery")),
    ("diversity", "Quality test", "Diversity Score", ("outcome", r"Moody's Minimum Diversity")),
    ("wal", "Quality test", "Weighted Average Life", ("outcome", r"Weighted Average Life Test")),
]


# ---------------------------------------------------------------------------
# Reading the report

def number(text) -> float:
    """A figure as BNY prints it: '1,817,091.03' -> 1817091.03, '4.23%' -> 4.23,
    '(10,610,622.37)' -> -10610622.37; '', '-' and '***' -> NaN."""
    s = str(text if text is not None else "").strip().replace(",", "").replace("%", "")
    if s in ("", "-", MASK):
        return float("nan")
    if s.startswith("(") and s.endswith(")"):
        return -float(s[1:-1])
    return float(s)


def rows_of(rows: list[list[str]], columns: list[str]) -> pd.DataFrame:
    """The rows of one of the report's tables that describe an asset (the second
    cell is an ISIN or LoanX ID), cut to the table's columns."""
    kept = [[(c or "").strip() for c in r[: len(columns)]] for r in rows
            if len(r) >= len(columns) and SECURITY_ID.match((r[1] or "").strip())]
    return pd.DataFrame(kept, columns=columns)


def _keyed(frame: pd.DataFrame) -> pd.DataFrame:
    """Index on security ID and principal balance as printed, numbered when an
    asset appears twice with the same balance."""
    frame = frame.copy()
    frame["n"] = frame.groupby(["security_id", "principal"]).cumcount()
    return frame.set_index(["security_id", "principal", "n"], drop=False)


def assets_from_tables(tables: dict[str, list[list[str]]]) -> pd.DataFrame:
    """One row per asset, joined from Asset Information I and II and the Ratings
    and Recovery Detail. The three tables list the same assets but not always in
    the same order, so they are joined on security ID and principal balance.
    Masked values become NaN. The obligor is the part of the description before
    " - ". Loans are the assets with a loan type in Asset Information I; bonds
    have none. An asset listed under Defaulted Obligations is flagged."""
    names = ["Asset Information I", "Asset Information II", "Ratings and Recovery Detail"]
    frames = [_keyed(rows_of(tables.get(n, []), TABLES[n])) for n in names]
    if any(f.empty for f in frames):
        raise ValueError("the report has no rows for " + ", ".join(n for n, f in zip(names, frames) if f.empty))
    a1, a2, rt = frames
    for name, frame in zip(names[1:], (a2, rt)):
        if not frame.index.sort_values().equals(a1.index.sort_values()):
            raise ValueError(f"{name} does not list the same assets as Asset Information I")
    a2, rt = a2.reindex(a1.index), rt.reindex(a1.index)
    defaulted = set(rows_of(tables.get(DEFAULTED, []), ["description", "security_id"])["security_id"])
    loan_type = a1["loan_type"]
    out = pd.DataFrame({
        "obligor_id": a1["description"].str.split(" - ").str[0].str.strip().str.lower(),
        "par": a1["principal"].map(number),
        "unfunded": a1["unfunded"].map(number).fillna(0.0),
        "loan": loan_type.ne(""),
        "delayed_draw": loan_type.str.contains("Delayed Draw|Revolv", case=False),
        "maturity": pd.to_datetime(a1["maturity"], format="%d-%b-%Y", errors="coerce"),
        "currency": a2["currency"],
        "cov_lite": a2["cov_lite"].str.lower().eq("yes"),
        "moodys_rating": rt["moodys_rating"].replace(MASK, np.nan),
        "moodys_dpr": rt["moodys_dpr"].replace(MASK, np.nan),
        "moodys_rr": rt["moodys_rr"].map(number) / 100,
        "moodys_industry": rt["moodys_industry"].replace(MASK, np.nan),
        "fitch_rating": rt["fitch_rating"].replace(MASK, np.nan),
        "fitch_rr": rt["fitch_rr"].map(number) / 100,
        "fitch_industry": rt["fitch_industry"].replace(MASK, np.nan),
        "defaulted": [sid in defaulted for sid in a1.index.get_level_values("security_id")],
    })
    for column, scale in (("moodys_rating", MOODYS), ("moodys_dpr", MOODYS), ("fitch_rating", FITCH)):
        unknown = sorted(set(out[column].dropna()) - set(scale))
        if unknown:
            raise ValueError(f"{column} has ratings that are not on the scale: {', '.join(unknown)}")
    return out.reset_index(drop=True)


def accruals_from_table(rows: list[list[str]]) -> pd.DataFrame:
    """The Interest Accrual Detail, one row per loan contract or bond, rates as
    decimals. A row with no base index but a rate is a fixed rate bond, and the
    rate is its coupon. A row with no base index and a zero rate is an undrawn
    commitment, which stays with the floating rate assets."""
    t = rows_of(rows, TABLES["Interest Accrual Detail"])
    rate = (t["index_rate"].map(number) / 100).fillna(0.0)
    fixed = t["base_index"].isin(["", "-"]) & (rate > 0)
    return pd.DataFrame({
        "par": t["principal"].map(number),
        "floating": ~fixed,
        "base_rate": rate.where(~fixed),
        "floor": (t["floor"].map(number) / 100).where(~fixed),
        "margin": (t["spread"].map(number) / 100).where(~fixed),
        "coupon": rate.where(fixed),
    })


def published_tests(lines: list[str]) -> pd.DataFrame:
    """BNY's results from the Compliance Tests pages, one row per test, every
    figure kept as printed. Collateral quality lines have no numerator or
    denominator."""
    rows = []
    for line in lines:
        m = TEST_LINE.match(line.strip())
        if m:
            rows.append({k: (v or "") for k, v in m.groupdict().items()})
    columns = ["test", "numerator", "denominator", "prior", "outcome", "sign", "requirement", "result"]
    return pd.DataFrame(rows, columns=columns)


def published_figures(lines: list[str]) -> dict[str, str]:
    """BNY's figures from the spread test page and the Notes Information page,
    as printed, keyed as in FIGURES. The first line that has a label wins."""
    out = {}
    for line in lines:
        for key, label in FIGURES.items():
            m = re.match(re.escape(label) + r"\s+(\(?[\d,]+(?:\.\d+)?\)?%?)(?:\s|$)", line.strip())
            if m and key not in out:
                out[key] = m.group(1)
    return out


@dataclasses.dataclass
class Report:
    deal: str
    determination_date: dt.date
    assets: pd.DataFrame
    accruals: pd.DataFrame
    tests: pd.DataFrame
    figures: dict[str, str]


def from_content(tables: dict[str, list[list[str]]], pages: list[str]) -> Report:
    """A Report from the tables and page texts pulled out of the PDF. The page
    title is a page's first line; the deal and the Determination Date come
    from the page footer."""
    lines = [line for text in pages for line in text.split("\n")]
    footers = [m for m in (FOOTER.match(line.strip()) for line in lines) if m]
    if not footers:
        raise ValueError("no page footer with the deal's name and Determination Date")
    compliance = [line for text in pages if text.split("\n", 1)[0].strip() == COMPLIANCE for line in text.split("\n")]
    report = Report(
        deal=footers[0]["deal"].strip(),
        determination_date=dt.datetime.strptime(footers[0]["date"], "%d-%b-%Y").date(),
        assets=assets_from_tables(tables),
        accruals=accruals_from_table(tables.get("Interest Accrual Detail", [])),
        tests=published_tests(compliance),
        figures=published_figures(lines),
    )
    if abs(report.accruals["par"].sum() - report.assets["par"].sum()) > 0.005:
        raise ValueError("the Interest Accrual Detail does not add up to the asset tables")
    return report


def read_report(path: pathlib.Path) -> Report:
    """Reads a Payment Date Report PDF in BNY's layout. Needs pdfplumber:
    pip install -e ".[report]"."""
    try:
        import pdfplumber
    except ImportError as err:
        raise RuntimeError('reading the trustee report needs pdfplumber: pip install -e ".[report]"') from err
    tables: dict[str, list[list[str]]] = {}
    pages = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            text = page.extract_text() or ""
            pages.append(text)
            title = text.split("\n", 1)[0].strip()
            if title in TABLES or title == DEFAULTED:
                for t in page.extract_tables():
                    tables.setdefault(title, []).extend([[(c or "").replace("\n", " ") for c in row] for row in t])
    return from_content(tables, pages)


def download(url: str, cache: pathlib.Path, refresh: bool = False) -> pathlib.Path:
    """The report at url, saved in cache/trustee/ the first time and read from
    there after."""
    from .rates import fetch

    name = pathlib.PurePosixPath(urllib.parse.urlparse(url).path).name or "report.pdf"
    path = pathlib.Path(cache) / "trustee" / name
    body = fetch(url, path, refresh, accept="application/pdf")
    if not body.startswith(b"%PDF"):
        raise ValueError(f"{url} did not return a PDF")
    return path


# ---------------------------------------------------------------------------
# Working the figures out again

def weighted_average_spread(report: Report, deal: Deal) -> dict:
    """Weighted Average Floating Spread and the fixed coupon adjustment
    (pp.282-285), from the Interest Accrual Detail with
    compliance.weighted_average_spread:

        funded spread  = sum of par x (margin + max(0, floor - max(base rate, 0))) over floating rows
        excess spread  = the Notes' EURIBOR x max(0, Aggregate Principal Balance - Target Par Amount)
        WAFS           = (funded + excess) / floating par, rounded up to 0.01%
        adjustment     = (par-weighted coupon, rounded up to 0.01%, - 4.5%) x fixed par / floating par

    The Notes' EURIBOR is the one the report prints for the Interest Period.
    Undrawn commitments carry no rate in the report, and BNY shows an Aggregate
    Unfunded Spread of zero, so they add to the floating par and nothing to the
    spread."""
    if "note_euribor" not in report.figures:
        raise ValueError("the report does not print the Notes' EURIBOR")
    a = report.accruals
    positions = pd.DataFrame({
        "par": a["par"], "funded": a["par"], "unfunded": 0.0, "commitment_fee": 0.0, "defaulted": False,
        "rate_type": np.where(a["floating"], "floating", "fixed"), "margin": a["margin"].fillna(0.0),
        "floor": a["floor"].fillna(0.0), "base_rate": a["base_rate"].fillna(0.0), "coupon": a["coupon"].fillna(0.0),
    })
    snapshot = C.Snapshot(report.determination_date, positions, 0.0, {}, number(report.figures["note_euribor"]) / 100)
    return C.weighted_average_spread(snapshot, deal)


def _disclosed(frame: pd.DataFrame, column: str) -> tuple[pd.DataFrame, float]:
    """The assets that show a value in column, and the par of those that don't."""
    shown = frame[column].notna()
    return frame[shown], float(frame.loc[~shown, "par"].sum())


def recompute(report: Report, deal: Deal, tables: Tables) -> dict[str, tuple[float, float]]:
    """Each measure in MEASURES worked out from the report's asset tables, as
    (value, par left out because a value it needs is masked). The formulas and
    roundings are the ones compliance.py uses for the made-up book:

        Moody's WARF   par-weighted rating factor of the default probability rating, rounded up
        Moody's WARR   par-weighted recovery rate, to the nearest 0.1%
        Fitch WARF     par-weighted rating factor, rounded down to 0.01
        Fitch WARR     par-weighted recovery rate, rounded up to 0.1%
        Diversity      Moody's Diversity Score over obligors and Moody's industries
        WAL            par-weighted years to maturity (days / 365, to 0.01), loans taken as bullets
        Caa, CCC       par rated Caa1 by Moody's or CCC+ by Fitch, or lower

    Defaulted Obligations are left out as compliance.py leaves them out."""
    a = report.assets
    perf = a[~a["defaulted"]]
    obligors = perf.groupby("obligor_id")["par"].sum().sort_values(ascending=False)
    industries = perf.groupby("fitch_industry")["par"].sum().sort_values(ascending=False)
    spread = weighted_average_spread(report, deal)

    m_dpr, m_dpr_out = _disclosed(a, "moodys_dpr")
    m_rr, m_rr_out = _disclosed(a, "moodys_rr")
    m_rating, m_rating_out = _disclosed(perf, "moodys_rating")
    f_rating, f_rating_out = _disclosed(a, "fitch_rating")
    f_perf, f_perf_out = _disclosed(perf, "fitch_rating")
    f_rr, f_rr_out = _disclosed(a, "fitch_rr")
    industry, industry_out = _disclosed(a, "moodys_industry")
    life = a.assign(average_life=((a["maturity"] - pd.Timestamp(report.determination_date)).dt.days / 365).round(2))

    def nth(series, k):
        return float(series.iloc[k]) if len(series) > k else 0.0

    return {
        "aggregate_principal_balance": (float(a["par"].sum()), 0.0),
        "senior_secured_loans": (float(perf.loc[perf["loan"], "par"].sum()), 0.0),
        "fixed_rate": (float(report.accruals.loc[~report.accruals["floating"], "par"].sum()), 0.0),
        "delayed_draw": (float(perf.loc[perf["delayed_draw"], "par"].sum()), 0.0),
        "cov_lite": (float(perf.loc[perf["cov_lite"], "par"].sum()), 0.0),
        "largest_obligor": (nth(obligors, 0), 0.0),
        "fourth_obligor": (nth(obligors, 3), 0.0),
        "top10_obligors": (float(obligors.iloc[:10].sum()), 0.0),
        "fitch_industry_1": (nth(industries, 0), 0.0),
        "fitch_industry_2": (nth(industries, 1), 0.0),
        "fitch_industry_top3": (float(industries.iloc[:3].sum()), 0.0),
        "moodys_caa": (float(m_rating.loc[m_rating["moodys_rating"].map(is_moodys_caa), "par"].sum()), m_rating_out),
        "fitch_ccc": (float(f_perf.loc[f_perf["fitch_rating"].map(is_fitch_ccc), "par"].sum()), f_perf_out),
        "funded_spread": (spread["funded_spread"], 0.0),
        "excess_funded_spread": (spread["excess_funded_spread"], 0.0),
        "weighted_average_floating_spread": (spread["wafs"], 0.0),
        "weighted_average_spread": (spread["total"], 0.0),
        "moodys_warf": (float(C.moodys_warf(m_dpr, tables)), m_dpr_out),
        "moodys_warr": (C.moodys_warr(m_rr), m_rr_out),
        "fitch_warf": (C.fitch_warf(f_rating, tables), f_rating_out),
        "fitch_warr": (C.fitch_warr(f_rr), f_rr_out),
        "diversity": (C.diversity_score(industry, tables), industry_out),
        "wal": (C.weighted_average_life(life), 0.0),
    }


# ---------------------------------------------------------------------------
# Setting them next to BNY's

def printed(value: float, like: str) -> str:
    """value printed the way BNY printed `like`: the same decimals, thousands
    separators and percent sign, rounded half up. A percentage is passed as a
    decimal: printed(0.042338, '4.23%') -> '4.23%'."""
    if not np.isfinite(value):
        return ""
    like = like.strip()
    percent = like.endswith("%")
    digits = like.rstrip("%").strip("()")
    decimals = len(digits.split(".")[1]) if "." in digits else 0
    x = Decimal(repr(float(value) * 100 if percent else float(value)))
    q = x.quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP)
    return f"{q:,.{decimals}f}" + ("%" if percent else "")


def _bny(report: Report, where: tuple[str, str]) -> tuple[str, pd.Series | None]:
    """BNY's printed figure for a measure, and its test line when it has one."""
    kind, key = where
    if kind == "figure":
        return report.figures.get(key, ""), None
    hits = report.tests[report.tests["test"].str.match(key)]
    if hits.empty:
        return "", None
    line = hits.iloc[0]
    return line[kind], line


def passes(value: float, sign: str, requirement: str) -> bool:
    """value against a requirement as BNY prints it ('>= 4.30%', '<= 2,921')."""
    limit = number(requirement) / (100 if requirement.strip().endswith("%") else 1)
    return value >= limit - 1e-12 if sign == ">=" else value <= limit + 1e-12


def check(report: Report, deal: Deal, tables: Tables) -> pd.DataFrame:
    """Every measure BNY prints a figure for, recomputed and set next to it.
    The frame holds totals only."""
    values = recompute(report, deal, tables)
    rows = []
    for key, group, label, where in MEASURES:
        bny, line = _bny(report, where)
        if not bny:
            continue
        value, masked = values[key]
        row = {"group": group, "measure": label, "bny": bny, "recomputed": printed(value, bny), "value": value,
               "masked_par": masked, "requirement": "", "bny_result": "", "result": ""}
        row["agrees"] = row["recomputed"] == bny.strip()
        if line is not None and where[0] == "outcome":
            row["requirement"] = f"{line['sign']} {line['requirement']}"
            row["bny_result"] = line["result"]
            row["result"] = "Passed" if passes(value, line["sign"], line["requirement"]) else "Failed"
        rows.append(row)
    columns = ["group", "measure", "bny", "recomputed", "agrees", "masked_par", "requirement", "bny_result", "result",
               "value"]
    return pd.DataFrame(rows, columns=columns)


def summary(report: Report, frame: pd.DataFrame, source: str) -> dict:
    """The totals for trustee_check.json: the report, what the public copy
    masks, and how many figures agree."""
    a = report.assets
    masked = {}
    for agency, column in (("moodys", "moodys_dpr"), ("fitch", "fitch_rating")):
        hidden = a[column].isna()
        masked[agency] = {"assets": int(hidden.sum()), "par": round(float(a.loc[hidden, "par"].sum()), 2)}
    tested = frame[frame["result"] != ""]
    return {
        "deal": report.deal,
        "determination_date": report.determination_date.isoformat(),
        "source": source,
        "asset_lines": int(len(a)),
        "obligors": int(a["obligor_id"].nunique()),
        "aggregate_principal_balance": round(float(a["par"].sum()), 2),
        "masked": masked,
        "figures": int(len(frame)),
        "agree": int(frame["agrees"].sum()),
        "tests": int(len(tested)),
        "same_result": int((tested["result"] == tested["bny_result"]).sum()),
        "rows": [{k: (round(v, 10) if isinstance(v, float) else v) for k, v in r.items()}
                 for r in frame.to_dict("records")],
    }


def describe(s: dict) -> str:
    """The printout for the command line."""
    m = s["masked"]
    lines = [
        f"{s['deal']}, Determination Date {s['determination_date']}: {s['asset_lines']} asset lines, "
        f"{s['obligors']} obligors, Aggregate Principal Balance {s['aggregate_principal_balance']:,.2f}.",
        f"The public report masks the Moody's rating of {m['moodys']['assets']} assets ({m['moodys']['par']:,.2f}) "
        f"and the Fitch rating of {m['fitch']['assets']} ({m['fitch']['par']:,.2f}).",
        f"{s['agree']} of {s['figures']} figures agree with BNY's as printed. The recomputed result matches BNY's "
        f"on {s['same_result']} of {s['tests']} quality tests.",
        "",
        f"{'Measure':<42}{'BNY':>18}{'Recomputed':>18}{'Masked par':>16}",
    ]
    for r in s["rows"]:
        flag = "" if r["agrees"] else "  differs"
        masked = f"{r['masked_par']:,.2f}" if r["masked_par"] else ""
        lines.append(f"{r['measure']:<42}{r['bny']:>18}{r['recomputed']:>18}{masked:>16}{flag}")
    return "\n".join(lines)


def write_outputs(frame: pd.DataFrame, s: dict, out: pathlib.Path) -> dict[str, pathlib.Path]:
    """trustee_check.csv and trustee_check.json in out. Totals only."""
    out = pathlib.Path(out)
    out.mkdir(parents=True, exist_ok=True)
    paths = {"csv": out / "trustee_check.csv", "json": out / "trustee_check.json"}
    frame.assign(value=frame["value"].round(10)).to_csv(paths["csv"], index=False)
    paths["json"].write_text(json.dumps(s, indent=2) + "\n")
    return paths
