"""The deal's tests on one day: coverage, collateral quality and portfolio profile.

Every function takes a Snapshot: the positions held on a trade date basis
(Book.state), the Principal Account on the same basis, and the Notes. Page
numbers are the offering circular's printed pages.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import math

import numpy as np
import pandas as pd

from .ratings import Tables, is_fitch_ccc, is_moodys_caa
from .terms import Deal


@dataclasses.dataclass
class Snapshot:
    as_of: dt.date
    positions: pd.DataFrame
    principal_cash: float
    note_balances: dict[str, float]
    note_euribor: float
    unpaid_pai: float = 0.0
    interest: dict | None = None


def _perf(p: pd.DataFrame) -> pd.DataFrame:
    return p[~p["defaulted"]]


def round_up(x: float, step: float) -> float:
    return math.ceil(round(x / step, 9)) * step


def round_down(x: float, step: float) -> float:
    return math.floor(round(x / step, 9)) * step


def round_half_up(x: float, step: float) -> float:
    return math.floor(round(x / step, 9) + 0.5) * step


# ---------------------------------------------------------------------------
# Balances

def moodys_collateral_value(p: pd.DataFrame) -> pd.Series:
    """Lower of Market Value and the Moody's Recovery Rate, times par (p.147)."""
    return np.minimum(p["price"], p["moodys_rr"]) * p["par"]


def fitch_collateral_value(p: pd.DataFrame) -> pd.Series:
    """Lower of Market Value and the Fitch Recovery Rate, times par (p.138)."""
    return np.minimum(p["price"], p["fitch_rr"]) * p["par"]


def principal_balance(p: pd.DataFrame, defaulted_at: str = "par") -> float:
    """Aggregate Principal Balance, with Defaulted Obligations at par, at
    their Moody's or Fitch Collateral Value, at the lower of the two (profile
    tests, p.152) or at par times Market Value (Event of Default, p.153)."""
    perf = _perf(p)["par"].sum()
    d = p[p["defaulted"]]
    if d.empty or defaulted_at == "par":
        return float(perf + d["par"].sum())
    values = {
        "moodys": moodys_collateral_value(d),
        "fitch": fitch_collateral_value(d),
        "lower": np.minimum(moodys_collateral_value(d), fitch_collateral_value(d)),
        "market": d["price"] * d["par"],
        "excluded": d["par"] * 0.0,
    }[defaulted_at]
    return float(perf + values.sum())


def collateral_balance(s: Snapshot, defaulted_at: str = "lower") -> float:
    """Aggregate Collateral Balance (p.116): the Portfolio Assets plus
    Principal Proceeds in the Principal Account."""
    return principal_balance(s.positions, defaulted_at) + s.principal_cash


# ---------------------------------------------------------------------------
# Caa/CCC Excess and the Adjusted Collateral Principal Amount

def caa_ccc_excess(s: Snapshot, deal: Deal) -> dict:
    """Caa/CCC Excess (pp.119-120): the larger of Moody's Caa1-and-below par
    over 7.5% of the Aggregate Collateral Balance and Fitch CCC+-and-below
    par over 7.5%, each excluding Defaulted Obligations. The excess is made of
    the bucket's lowest-priced assets."""
    limit = deal.number("caa_ccc_limit")
    perf = _perf(s.positions)
    caa = perf[[is_moodys_caa(r) for r in perf["moodys_rating"]]]
    ccc = perf[[is_fitch_ccc(r) for r in perf["fitch_rating"]]]
    m_excess = max(0.0, caa["par"].sum() - limit * collateral_balance(s, "moodys"))
    f_excess = max(0.0, ccc["par"].sum() - limit * collateral_balance(s, "fitch"))
    agency, bucket, excess = ("Moody's", caa, m_excess) if m_excess >= f_excess else ("Fitch", ccc, f_excess)
    members, left = [], excess
    for row in bucket.sort_values(["price", "position_id"]).itertuples():
        if left <= 0.005:
            break
        take = min(row.par, left)
        members.append((row.position_id, take, row.price))
        left -= take
    return {"moodys_bucket": float(caa["par"].sum()), "fitch_bucket": float(ccc["par"].sum()),
            "moodys_excess": m_excess, "fitch_excess": f_excess, "excess": excess, "agency": agency, "members": members}


def adjusted_collateral_principal_amount(s: Snapshot, deal: Deal) -> dict:
    """ACPA (pp.113-114):

        (a) par of Portfolio Assets other than Defaulted and Discount Obligations
      + (b) Principal Proceeds in the Principal Account
      + (c) each Defaulted Obligation at the lower of its Moody's and Fitch Collateral Values
      + (d) each Discount Obligation at its purchase price times par
      - (e) the Excess Caa/CCC Adjustment Amount: for the assets in the excess, par less
            Market Value times par
      + (g) unpaid accrued interest bought with Principal Proceeds

    An asset in more than one category counts once, in the one that gives the
    lowest amount."""
    p = s.positions
    perf = _perf(p)
    a = float(perf.loc[~perf["discount"], "par"].sum())
    d_rows = p[p["defaulted"]]
    c = float(np.minimum(moodys_collateral_value(d_rows), fitch_collateral_value(d_rows)).sum())
    disc = perf[perf["discount"]]
    d = float((disc["purchase_price"] * disc["par"]).sum())
    excess = caa_ccc_excess(s, deal)
    by_id = perf.set_index("position_id")
    e = 0.0
    for pid, take, price in excess["members"]:
        base = by_id.loc[pid, "purchase_price"] if by_id.loc[pid, "discount"] else 1.0
        e += take * max(0.0, base - price)
    total = a + s.principal_cash + c + d - e + s.unpaid_pai
    return {"performing_par": a, "principal_cash": s.principal_cash, "defaulted_value": c, "discount_value": d,
            "caa_ccc_adjustment": e, "purchased_accrued_interest": s.unpaid_pai, "total": total, "excess": excess}


# ---------------------------------------------------------------------------
# Coverage tests

def par_value_ratio(acpa: float, balances: dict[str, float], classes: list[str]) -> float:
    """ACPA over the Principal Amount Outstanding, Deferred Interest
    included, of the class tested and every class above it (p.120)."""
    return acpa / sum(balances[c] for c in classes)


def interest_coverage_ratio(amount: float, note_interest: dict[str, float], classes: list[str]) -> float:
    """Interest Coverage Amount over the scheduled interest on the class
    tested and every class above it (p.120)."""
    return amount / sum(note_interest[c] for c in classes)


def coverage_tests(s: Snapshot, deal: Deal, acpa: float, in_reinvestment_period: bool) -> pd.DataFrame:
    rows = []
    for t in deal.coverage.itertuples():
        classes = t.classes.split()
        if t.kind == "par_value":
            numerator = acpa
            denominator = sum(s.note_balances[c] for c in classes)
            label = f"Class {t.test} Par Value"
        else:
            if s.interest is None:
                continue
            numerator = s.interest["coverage_amount"]
            denominator = sum(s.interest["note_interest"][c] for c in classes)
            label = f"Class {t.test} Interest Coverage"
        ratio = numerator / denominator
        applies = not (t.applies == "after_reinvestment_period" and in_reinvestment_period)
        rows.append({"test": label, "kind": t.kind, "numerator": numerator, "denominator": denominator, "ratio": ratio,
                     "required": t.required, "cushion": numerator - t.required * denominator, "passed": ratio >= t.required - 1e-12,
                     "applies": applies, "clause": t.cure_clause, "page": int(t.page)})
    frame = pd.DataFrame(rows)
    if in_reinvestment_period:
        f = frame[frame["test"] == "Class F Par Value"].iloc[0]
        level = deal.number("reinvestment_test")
        frame = pd.concat([frame, pd.DataFrame([{
            "test": "Reinvestment Test (Class F Par Value)", "kind": "reinvestment", "numerator": f["numerator"],
            "denominator": f["denominator"], "ratio": f["ratio"], "required": level,
            "cushion": f["numerator"] - level * f["denominator"], "passed": f["ratio"] >= level - 1e-12,
            "applies": True, "clause": "Y", "page": deal.pages["reinvestment_test"]}])], ignore_index=True)
    return frame


def event_of_default_ratio(s: Snapshot, deal: Deal) -> dict:
    """Condition 10(a)(viii) (p.221): the Aggregate Collateral Balance, with
    Defaulted Obligations at par times Market Value, over the Class A Notes."""
    numerator = collateral_balance(s, "market")
    ratio = numerator / s.note_balances["A"]
    level = deal.number("event_of_default_ratio")
    return {"numerator": numerator, "ratio": ratio, "required": level, "passed": ratio >= level}


# ---------------------------------------------------------------------------
# Collateral quality tests

def moodys_warf(p: pd.DataFrame, tables: Tables) -> int:
    """Moody's Weighted Average Rating Factor (p.280): par-weighted rating
    factor of the Moody's default probability ratings, Defaulted Obligations
    left out, rounded up to a whole number."""
    q = _perf(p)
    raw = (q["par"] * q["moodys_dpr"].map(tables.moodys_factor)).sum() / q["par"].sum()
    return int(math.ceil(round(raw, 9)))


def fitch_warf(p: pd.DataFrame, tables: Tables) -> float:
    """Fitch Weighted Average Rating Factor (p.289): par-weighted over every
    Portfolio Asset, as the definition reads, rounded down to two decimals."""
    raw = (p["par"] * p["fitch_rating"].map(tables.fitch_factor)).sum() / p["par"].sum()
    return round_down(raw, 0.01)


def moodys_warr(p: pd.DataFrame) -> float:
    """Weighted Average Moody's Recovery Rate (p.282), Defaulted Obligations
    left out, rounded to the nearest 0.1%."""
    q = _perf(p)
    return round_half_up((q["par"] * q["moodys_rr"]).sum() / q["par"].sum(), 0.001)


def fitch_warr(p: pd.DataFrame) -> float:
    """Fitch Weighted Average Recovery Rate (p.290), rounded up to 0.1%."""
    return round_up((p["par"] * p["fitch_rr"]).sum() / p["par"].sum(), 0.001)


def diversity_score(p: pd.DataFrame, tables: Tables) -> float:
    """Moody's Diversity Score (p.279), Defaulted Obligations left out:
    each obligor counts for at most one average obligor, the counts are summed
    by Moody's industry, and each industry's sum maps to a diversity score in
    the table (the lower score when it falls between two rows)."""
    q = _perf(p)
    obligors = q.groupby("obligor_id").agg(par=("par", "sum"), industry=("moodys_industry", "first"))
    average = obligors["par"].sum() / len(obligors)
    obligors["units"] = np.minimum(1.0, obligors["par"] / average)
    table = tables.diversity
    score = 0.0
    for units in obligors.groupby("industry")["units"].sum():
        rows = table[table["unit_score"] <= units + 1e-12]
        score += float(rows["diversity_score"].iloc[-1])
    return score


def weighted_average_spread(s: Snapshot, deal: Deal) -> dict:
    """Weighted Average Floating Spread (pp.282-284) and the coupon adjustment.

        WAFS = (Aggregate Funded Spread + Aggregate Unfunded Spread + Aggregate Excess Funded Spread)
               / par of floating rate Portfolio Assets, rounded up to 0.01%

    Funded spread is each floating asset's margin (plus any floor above the
    current EURIBOR) on its funded par; unfunded spread is the commitment fee
    on undrawn commitments; excess funded spread is the Notes' EURIBOR on the
    par held above the Target Par Amount. The coupon adjustment adds
    (weighted fixed coupon - 4.5%) x fixed par / floating par."""
    q = _perf(s.positions)
    flt = q[q["rate_type"] == "floating"]
    floor_benefit = []
    for r in flt.itertuples():
        if r.floor is None or (isinstance(r.floor, float) and math.isnan(r.floor)):
            floor_benefit.append(min(r.base_rate, 0.0))
        else:
            floor_benefit.append(max(0.0, r.floor - max(r.base_rate, 0.0)))
    funded = float((flt["funded"] * (flt["margin"] + np.array(floor_benefit, dtype=float))).sum())
    unfunded = float((flt["unfunded"] * flt["commitment_fee"]).sum())
    over_par = max(0.0, q["par"].sum() - deal.number("target_par"))
    excess = s.note_euribor * over_par
    floating_par = float(flt["par"].sum())
    wafs = round_up((funded + unfunded + excess) / floating_par, 0.0001)
    fixed = q[q["rate_type"] == "fixed"]
    fixed_par = float(fixed["par"].sum())
    if fixed_par > 0:
        wafc = round_up((fixed["coupon"] * fixed["par"]).sum() / fixed_par, 0.0001)
        adjustment = (wafc - deal.number("reference_fixed_coupon")) * fixed_par / floating_par
    else:
        wafc, adjustment = 0.0, 0.0
    return {"funded_spread": funded, "unfunded_spread": unfunded, "excess_funded_spread": excess,
            "floating_par": floating_par, "wafs": wafs, "fixed_par": fixed_par, "wafc": wafc,
            "coupon_adjustment": adjustment, "total": wafs + adjustment}


def weighted_average_life(p: pd.DataFrame) -> float:
    """Weighted Average Life (p.291): par-weighted Average Life of the
    Portfolio Assets other than Defaulted Obligations."""
    q = _perf(p)
    return float((q["par"] * q["average_life"]).sum() / q["par"].sum())


def wal_limit(as_of: dt.date, deal: Deal) -> float:
    """Weighted Average Life Test (p.291): years from the Issue Date to
    29 September 2031, less a quarter of a year for every full quarter since
    the Issue Date, never below zero."""
    issue = deal.date("issue_date")
    ref = deal.date("wal_reference_date")
    years = ((ref.year - issue.year) * 12 + ref.month - issue.month) / 12
    months = (as_of.year - issue.year) * 12 + as_of.month - issue.month - (1 if as_of.day < issue.day else 0)
    return max(0.0, years - (months // 3) / 4)


def _interpolate(frame: pd.DataFrame, row: float, col: float) -> float:
    """Linear in both directions between the adjacent rows and columns."""
    rows, cols = list(frame.index), list(frame.columns)

    def bracket(values, x):
        if x <= values[0]:
            return values[0], values[0], 0.0
        if x >= values[-1]:
            return values[-1], values[-1], 0.0
        for lo, hi in zip(values, values[1:]):
            if lo <= x <= hi:
                return lo, hi, (x - lo) / (hi - lo)
        raise ValueError(x)

    r0, r1, wr = bracket(rows, row)
    c0, c1, wc = bracket(cols, col)
    top = frame.loc[r0, c0] * (1 - wc) + frame.loc[r0, c1] * wc
    bottom = frame.loc[r1, c0] * (1 - wc) + frame.loc[r1, c1] * wc
    return float(top * (1 - wr) + bottom * wr)


def _bracket_multiplier(wafs: float, brackets: list[tuple[float, float]]) -> float:
    """The value for the bracket the spread falls in: the first bracket runs
    from 3.0% up to and including its bound, each later one from above the
    previous bound up to and including its own."""
    if wafs < 0.030 - 1e-12:
        return 0.0
    for upper, value in brackets:
        if wafs <= upper + 1e-12:
            return value
    return brackets[-1][1]


WARF_RECOVERY_MULTIPLIERS = [(0.036, 37), (0.040, 53), (0.054, 66), (0.058, 71), (math.inf, 80)]
WARR_WARF_DIVISORS = [(0.038, 65), (0.044, 70), (0.054, 78), (math.inf, 85)]


def moodys_matrix(deal: Deal, wafs: float, warr: float, warf: float) -> dict:
    """The Moody's limits for the case the manager elected (pp.278-282).

        matrix WARF   = the Moody's Test Matrix at the elected spread row and diversity column
        adjustment    = (min(WARR, 60%) x 100 - 45) x multiplier, not below zero
        maximum WARF  = matrix WARF + adjustment, at most 3,350
        minimum WARR  = 45% - (matrix WARF - WARF) / divisor / 100, not below 35%
        minimum WAS   = the elected spread

    The multiplier (66 for spreads above 4.0% up to 5.4%) and the divisor
    (70 above 3.8% up to 4.4%) depend on the Weighted Average Floating Spread.
    All of the recovery adjustment goes to the WARF test, as the
    Collateral Administrator applies it when the manager designates nothing."""
    was = float(deal.elections["moodys_min_was"])
    diversity = float(deal.elections["moodys_min_diversity"])
    matrix_warf = _interpolate(deal.moodys_matrix, was, diversity)
    recovery = min(warr, deal.number("moodys_recovery_cap"))
    adjustment = max(0.0, (recovery * 100 - deal.number("moodys_warr_base") * 100) * _bracket_multiplier(wafs, WARF_RECOVERY_MULTIPLIERS))
    max_warf = min(deal.number("moodys_warf_cap"), matrix_warf + adjustment)
    divisor = _bracket_multiplier(wafs, WARR_WARF_DIVISORS)
    warf_adjustment = max(0.0, (matrix_warf - warf) / divisor / 100) if divisor else 0.0
    min_warr = max(deal.number("moodys_warr_floor"), deal.number("moodys_warr_base") - warf_adjustment)
    return {"matrix_warf": matrix_warf, "recovery_adjustment": adjustment, "max_warf": max_warf, "min_warr": min_warr,
            "min_was": was, "min_diversity": diversity}


def fitch_matrix(deal: Deal) -> dict:
    """The Fitch limits for the elected case (pp.285-289): maximum WARF is the
    elected column, minimum WAS the elected row, and the minimum recovery rate
    the matrix value between them."""
    frame = deal.fitch_matrices[deal.elections["fitch_matrix"]]
    was = float(deal.elections["fitch_min_was"])
    warf = float(deal.elections["fitch_max_warf"])
    return {"max_warf": warf, "min_was": was, "min_warr": _interpolate(frame, was, warf)}


def quality_tests(s: Snapshot, deal: Deal, tables: Tables) -> tuple[pd.DataFrame, dict]:
    p = s.positions
    was = weighted_average_spread(s, deal)
    m_warf, m_warr = moodys_warf(p, tables), moodys_warr(p)
    moodys = moodys_matrix(deal, was["wafs"], m_warr, m_warf)
    fitch = fitch_matrix(deal)
    div = diversity_score(p, tables)
    wal = weighted_average_life(p)
    f_warf, f_warr = fitch_warf(p, tables), fitch_warr(p)
    rows = [
        ("Moody's Minimum Diversity", div, moodys["min_diversity"], "min", 279),
        ("Moody's Maximum Weighted Average Rating Factor", m_warf, moodys["max_warf"], "max", 280),
        ("Moody's Minimum Weighted Average Recovery Rate", m_warr, moodys["min_warr"], "min", 282),
        ("Moody's Minimum Weighted Average Spread", was["total"], moodys["min_was"], "min", 282),
        ("Fitch Maximum Weighted Average Rating Factor", f_warf, fitch["max_warf"], "max", 289),
        ("Fitch Minimum Weighted Average Recovery Rate", f_warr, fitch["min_warr"], "min", 290),
        ("Fitch Minimum Weighted Average Spread", was["total"], fitch["min_was"], "min", 291),
        ("Weighted Average Life", wal, wal_limit(s.as_of, deal), "max", 291),
    ]
    frame = pd.DataFrame([{"test": t, "value": v, "limit": lim, "kind": k,
                           "passed": (v >= lim - 1e-12) if k == "min" else (v <= lim + 1e-12), "page": pg}
                          for t, v, lim, k, pg in rows])
    return frame, {"spread": was, "moodys": moodys, "fitch": fitch, "diversity": div, "moodys_warf": m_warf,
                   "moodys_warr": m_warr, "fitch_warf": f_warf, "fitch_warr": f_warr, "wal": wal}


# ---------------------------------------------------------------------------
# Portfolio profile tests

def profile_measures(s: Snapshot) -> dict[str, float]:
    """Each Portfolio Profile Test measure as a share of the Aggregate
    Collateral Balance, Defaulted Obligations at the lower of their two
    Collateral Values and left out of every numerator (pp.274-276)."""
    p = s.positions
    q = _perf(p)
    acb = collateral_balance(s, "lower")
    obligors = q.groupby("obligor_id")["par"].sum().sort_values(ascending=False)
    industries = q.groupby("fitch_industry")["par"].sum().sort_values(ascending=False)
    senior = q[q["asset_type"].isin(["senior_secured_loan", "senior_secured_bond"])]["par"].sum()

    def share(x):
        return float(x) / acb

    def nth(series, k):
        return float(series.iloc[k]) if len(series) > k else 0.0

    return {
        "senior_secured_with_cash": share(senior + s.principal_cash),
        "senior_secured_loans": share(q.loc[q["asset_type"] == "senior_secured_loan", "par"].sum()),
        "unsecured_second_lien_hy": share(q.loc[q["asset_type"].isin(["second_lien_loan", "unsecured_loan", "high_yield_bond"]), "par"].sum()),
        "largest_obligor": share(nth(obligors, 0)),
        "fourth_obligor": share(nth(obligors, 3)),
        "largest_unsecured_obligor": 0.0,
        "non_euro": 0.0,
        "participations": 0.0,
        "discount": share(q.loc[q["discount"], "par"].sum()),
        "current_pay": 0.0,
        "annual_pay": 0.0,
        "revolving": share(q.loc[q["revolving"], "par"].sum()),
        "fitch_ccc": share(q.loc[[is_fitch_ccc(r) for r in q["fitch_rating"]], "par"].sum()),
        "moodys_caa": share(q.loc[[is_moodys_caa(r) for r in q["moodys_rating"]], "par"].sum()),
        "corporate_rescue": 0.0,
        "fixed_rate": share(q.loc[q["rate_type"] == "fixed", "par"].sum()),
        "fitch_industry_1": share(nth(industries, 0)),
        "fitch_industry_2": share(nth(industries, 1)),
        "fitch_industry_top3": share(industries.iloc[:3].sum()),
        "cov_lite": share(q.loc[q["cov_lite"], "par"].sum()),
        "bridge": 0.0,
        "credit_estimate": 0.0,
        "top10_obligors": share(obligors.iloc[:10].sum()),
    }


def profile_tests(s: Snapshot, deal: Deal) -> pd.DataFrame:
    """Percentages are rounded down to 0.1% for tests (c) to (z) and up for
    (a) and (b) before they are compared (p.276)."""
    measures = profile_measures(s)
    rows = []
    for t in deal.profile.itertuples():
        raw = measures[t.measure]
        value = round_up(raw, 0.001) if t.rounding == "up" else round_down(raw, 0.001)
        passed = value >= t.limit - 1e-12 if t.kind == "min" else value <= t.limit + 1e-12
        rows.append({"code": t.code, "test": t.test, "measure": t.measure, "raw": raw, "value": value, "limit": t.limit,
                     "kind": t.kind, "passed": passed, "page": int(t.page)})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Everything at once

@dataclasses.dataclass
class TestResults:
    as_of: dt.date
    acpa: dict
    coverage: pd.DataFrame
    quality: pd.DataFrame
    profile: pd.DataFrame
    metrics: dict
    event_of_default: dict
    collateral_balance: float
    principal_balance: float


def run_tests(s: Snapshot, deal: Deal, tables: Tables) -> TestResults:
    in_rp = s.as_of <= deal.date("reinvestment_period_end")
    acpa = adjusted_collateral_principal_amount(s, deal)
    quality, metrics = quality_tests(s, deal, tables)
    return TestResults(
        as_of=s.as_of,
        acpa=acpa,
        coverage=coverage_tests(s, deal, acpa["total"], in_rp),
        quality=quality,
        profile=profile_tests(s, deal),
        metrics=metrics,
        event_of_default=event_of_default_ratio(s, deal),
        collateral_balance=collateral_balance(s, "lower"),
        principal_balance=principal_balance(s.positions, "par"),
    )
