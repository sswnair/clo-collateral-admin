"""Rating scales, rating factors and recovery rates, from data/reference/.

Moody's Rating Factors (offering circular p.280) and Fitch Rating Factors
(p.289) are the agencies' published tables as the deal states them. Moody's
recovery rates depend on how many notches the asset's own rating sits above or
below the obligor's default probability rating (Annex B, p.389). Fitch's come
from a recovery rating where one exists, and otherwise from the asset's
seniority and the obligor's country group (p.290).
"""

from __future__ import annotations

import dataclasses
import pathlib

import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parents[2]
REFERENCE_DIR = ROOT / "data" / "reference"

MOODYS = ["Aaa", "Aa1", "Aa2", "Aa3", "A1", "A2", "A3", "Baa1", "Baa2", "Baa3", "Ba1", "Ba2", "Ba3",
          "B1", "B2", "B3", "Caa1", "Caa2", "Caa3", "Ca", "C"]
FITCH = ["AAA", "AA+", "AA", "AA-", "A+", "A", "A-", "BBB+", "BBB", "BBB-", "BB+", "BB", "BB-",
         "B+", "B", "B-", "CCC+", "CCC", "CCC-", "CC", "C", "DDD", "DD", "D"]

ASSET_COLUMNS = {
    "senior_secured_loan": "senior_secured_loan",
    "senior_secured_bond": "second_lien_or_senior_secured_bond",
    "second_lien_loan": "second_lien_or_senior_secured_bond",
    "unsecured_loan": "unsecured_or_high_yield",
    "high_yield_bond": "unsecured_or_high_yield",
}
FITCH_CATEGORY = {
    "senior_secured_loan": "strong",
    "senior_secured_bond": "senior_secured_bond",
    "unsecured_loan": "moderate",
}


@dataclasses.dataclass
class Tables:
    moodys_factor: dict[str, float]
    fitch_factor: dict[str, float]
    moodys_recovery: pd.DataFrame
    fitch_recovery_rating: dict[str, float]
    fitch_group_rate: dict[tuple[int, str], float]
    country_group: dict[str, int]
    diversity: pd.DataFrame


def load_tables(folder: pathlib.Path = REFERENCE_DIR) -> Tables:
    folder = pathlib.Path(folder)
    moodys = pd.read_csv(folder / "moodys_rating_factors.csv")
    fitch = pd.read_csv(folder / "fitch_rating_factors.csv")
    recovery = pd.read_csv(folder / "moodys_recovery_rates.csv").set_index("notches")
    fitch_rr = pd.read_csv(folder / "fitch_recovery_rates.csv")
    rr = {r.key: r.rate for r in fitch_rr.itertuples() if r.basis == "recovery_rating"}
    group = {(int(r.basis[-1]), r.key): r.rate for r in fitch_rr.itertuples() if r.basis.startswith("group_")}
    countries = pd.read_csv(folder / "fitch_country_groups.csv")
    return Tables(
        moodys_factor=dict(zip(moodys["rating"], moodys["factor"].astype(float))),
        fitch_factor=dict(zip(fitch["rating"], fitch["factor"].astype(float))),
        moodys_recovery=recovery,
        fitch_recovery_rating=rr,
        fitch_group_rate=group,
        country_group=dict(zip(countries["country"], countries["group"].astype(int))),
        diversity=pd.read_csv(folder / "moodys_diversity_table.csv"),
    )


def notch(rating: str, n: int, scale: list[str]) -> str:
    """The rating n notches lower (n > 0) or higher (n < 0), kept on the scale."""
    i = min(max(scale.index(rating) + n, 0), len(scale) - 1)
    return scale[i]


def moodys_notches_above(facility: str, default_probability: str) -> int:
    """How many notches the asset's Moody's Rating sits above the obligor's
    default probability rating: a B2 loan of a B3 obligor is +1."""
    return MOODYS.index(default_probability) - MOODYS.index(facility)


def moodys_recovery_rate(tables: Tables, asset_type: str, facility: str, default_probability: str) -> float:
    """Annex B (p.389): the rate for the asset type at the notch difference,
    which is capped at +2 and floored at -3."""
    diff = max(min(moodys_notches_above(facility, default_probability), 2), -3)
    return float(tables.moodys_recovery.loc[diff, ASSET_COLUMNS[asset_type]])


def fitch_recovery_rate(tables: Tables, asset_type: str, recovery_rating: str, country: str) -> float:
    """p.290: a Fitch recovery rating (RR1 to RR6) sets the rate; without one,
    a senior secured loan is 'Strong' and a senior secured bond has its own
    row, in the obligor's country group (group 3 if not listed)."""
    if recovery_rating:
        return tables.fitch_recovery_rating[recovery_rating]
    group = tables.country_group.get(country, 3)
    category = FITCH_CATEGORY.get(asset_type, "weak")
    if group == 3 and category == "senior_secured_bond":
        category = "strong"
    return tables.fitch_group_rate[(group, category)]


def is_moodys_caa(rating: str) -> bool:
    """Caa1 or lower (Moody's Caa Obligations, p.146). The caller excludes
    Defaulted Obligations."""
    return MOODYS.index(rating) >= MOODYS.index("Caa1")


def is_fitch_ccc(rating: str) -> bool:
    """CCC+ or lower (Fitch CCC Obligations, p.138)."""
    return FITCH.index(rating) >= FITCH.index("CCC+")


def is_moodys_default_rating(rating: str) -> bool:
    """Ca or C: a Defaulted Obligation by rating (definition (d), p.129)."""
    return rating in ("Ca", "C")


def is_fitch_default_rating(rating: str) -> bool:
    """CC or below (definition (d), p.129)."""
    return FITCH.index(rating) >= FITCH.index("CC")
