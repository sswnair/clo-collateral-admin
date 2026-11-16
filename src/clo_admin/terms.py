"""The deal's terms, read from data/deal/.

Every number in data/deal/ is transcribed from the Bosphorus CLO VIII DAC
offering circular, with its printed page, except the elected test matrix
cases and the Notes' EURIBOR fixing, which come from the trustee's report for
the 15 April 2025 Payment Date.
"""

from __future__ import annotations

import csv
import dataclasses
import datetime as dt
import pathlib

import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parents[2]
DEAL_DIR = ROOT / "data" / "deal"
RATED = ("A", "B", "C", "D", "E", "F")


@dataclasses.dataclass(frozen=True)
class NoteClass:
    name: str
    principal: float
    margin: float
    deferrable: bool
    issue_price: float


@dataclasses.dataclass
class Deal:
    terms: dict[str, str]
    pages: dict[str, int]
    notes: dict[str, NoteClass]
    coverage: pd.DataFrame
    profile: pd.DataFrame
    elections: dict[str, str]
    moodys_matrix: pd.DataFrame
    fitch_matrices: dict[str, pd.DataFrame]
    interest_steps: pd.DataFrame
    principal_steps: pd.DataFrame
    note_rates: pd.DataFrame

    def number(self, key: str) -> float:
        return float(self.terms[key])

    def date(self, key: str) -> dt.date:
        return dt.date.fromisoformat(self.terms[key])

    def note_euribor(self, period_start: dt.date) -> float:
        """EURIBOR on the Notes for the Interest Period starting on period_start."""
        rows = self.note_rates[self.note_rates["period_start"] == period_start.isoformat()]
        if rows.empty:
            raise ValueError(f"no EURIBOR fixing for the Notes from {period_start}")
        return float(rows["euribor"].iloc[0])

    def senior_classes(self, test_class: str) -> list[str]:
        """The class tested and every class above it: 'C' -> A, B, C."""
        if test_class == "A/B":
            return ["A", "B"]
        return list(RATED[: RATED.index(test_class) + 1])


def _read(name: str, folder: pathlib.Path) -> pd.DataFrame:
    return pd.read_csv(folder / name, dtype=str, keep_default_na=False)


def _matrix(path: pathlib.Path) -> pd.DataFrame:
    frame = pd.read_csv(path)
    frame = frame.set_index("min_was")
    frame.columns = [int(c) for c in frame.columns]
    return frame.astype(float)


def load_deal(folder: pathlib.Path = DEAL_DIR) -> Deal:
    folder = pathlib.Path(folder)
    terms, pages = {}, {}
    with open(folder / "terms.csv", newline="") as f:
        for row in csv.DictReader(f):
            terms[row["key"]] = row["value"]
            pages[row["key"]] = int(row["page"])
    notes = {}
    for row in _read("notes.csv", folder).to_dict("records"):
        notes[row["class"]] = NoteClass(
            name=row["class"],
            principal=float(row["principal"]),
            margin=float(row["margin"]) if row["margin"] else 0.0,
            deferrable=row["deferrable"] == "yes",
            issue_price=float(row["issue_price"]),
        )
    coverage = _read("coverage_tests.csv", folder)
    coverage["required"] = coverage["required"].astype(float)
    profile = _read("profile_tests.csv", folder)
    profile["limit"] = profile["limit"].astype(float)
    elections = dict(_read("elections.csv", folder)[["key", "value"]].itertuples(index=False, name=None))
    return Deal(
        terms=terms,
        pages=pages,
        notes=notes,
        coverage=coverage,
        profile=profile,
        elections=elections,
        moodys_matrix=_matrix(folder / "moodys_test_matrix.csv"),
        fitch_matrices={"A": _matrix(folder / "fitch_test_matrix_a.csv"), "B": _matrix(folder / "fitch_test_matrix_b.csv")},
        interest_steps=_read("interest_waterfall.csv", folder).rename(columns={"class": "cls"}),
        principal_steps=_read("principal_waterfall.csv", folder).rename(columns={"class": "cls"}),
        note_rates=_read("note_rates.csv", folder),
    )
