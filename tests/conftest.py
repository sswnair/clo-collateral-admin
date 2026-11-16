import datetime as dt

import pandas as pd
import pytest

from clo_admin.compliance import Snapshot
from clo_admin.ratings import load_tables
from clo_admin.terms import load_deal

DEFAULTS = {
    "obligor": "", "facility": "Term Loan B", "asset_type": "senior_secured_loan", "rate_type": "floating",
    "margin": 0.04, "floor": 0.0, "base_rate": 0.027, "coupon": 0.0, "commitment_fee": 0.0,
    "maturity": dt.date(2030, 1, 31), "moodys_dpr": "B2", "moodys_rating": "B2", "fitch_rating": "B",
    "fitch_recovery_rating": "", "country": "France", "fitch_industry": "Business Services",
    "moodys_industry": "Services: Business", "price": 0.99, "purchase_price": 1.0, "defaulted": False,
    "cov_lite": False, "discount": False, "revolving": False, "moodys_rr": 0.45, "fitch_rr": 0.65,
    "average_life": 5.0,
}


def positions(*rows) -> pd.DataFrame:
    """A small portfolio: each row overrides the defaults above."""
    out = []
    for k, row in enumerate(rows):
        r = dict(DEFAULTS)
        r.update({"position_id": f"P{k + 1}", "obligor_id": f"O{k + 1}"})
        r.update(row)
        r.setdefault("funded", r["par"])
        r["unfunded"] = r["par"] - r["funded"]
        out.append(r)
    return pd.DataFrame(out)


def snapshot(rows, cash=0.0, balances=None, euribor=0.02785, as_of=dt.date(2025, 4, 3), interest=None) -> Snapshot:
    notes = balances or {"A": 183e6, "B": 30e6, "C": 19.125e6, "D": 17.25e6, "E": 17.625e6, "F": 6e6}
    return Snapshot(as_of, positions(*rows), cash, notes, euribor, interest=interest)


@pytest.fixture(scope="session")
def deal():
    return load_deal()


@pytest.fixture(scope="session")
def tables():
    return load_tables()
