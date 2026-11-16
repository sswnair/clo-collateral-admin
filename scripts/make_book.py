"""Write the made-up book in data/book/.

The borrowers, loans, prices, agent notices, trades, invoices and bank
statement are all invented. The portfolio is built to look like the one
Bosphorus CLO VIII reported on 3 April 2025 in aggregate (par, rating mix,
spread, industry and obligor concentration), without using any of its assets.

The statement is the cash the accounts would have seen, with ten errors
planted in it: late payments, short payments, a misallocation, a duplicate and
two receipts nobody can identify at first. planted_breaks.csv lists them, so
the tests can check the reconciliation finds them all and nothing else.

    python scripts/make_book.py
"""

from __future__ import annotations

import csv
import datetime as dt
import pathlib
import sys

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from clo_admin.dates import add_months, calendars  # noqa: E402
from clo_admin.ledger import commitment_fee, expected_items  # noqa: E402
from clo_admin.portfolio import load_book  # noqa: E402
from clo_admin.rates import Euribor, cents  # noqa: E402

OUT = ROOT / "data" / "book"
D = dt.date
START, END = D(2025, 1, 4), D(2025, 4, 3)
FIRST_PD = D(2025, 1, 15)
DEAL, LMA = calendars()
EURIBOR = Euribor.sample()
rng = np.random.default_rng(20250403)

INDUSTRIES = [  # Fitch industry, Moody's industry, borrowers
    ("Healthcare & Pharmaceuticals", "Healthcare & Pharmaceuticals", 19),
    ("Business Services", "Services: Business", 15),
    ("Computers & Electronics", "High Tech Industries", 13),
    ("Chemicals", "Chemicals, Plastics & Rubber", 11),
    ("Telecommunications", "Telecommunications", 10),
    ("Broadcasting & Media", "Media: Broadcasting & Subscription", 9),
    ("Food, Beverage & Tobacco", "Beverage, Food & Tobacco", 9),
    ("Industrial & Manufacturing", "Capital Equipment", 9),
    ("Consumer Products", "Consumer goods: Non-durable", 8),
    ("Building & Materials", "Construction & Building", 8),
    ("Gaming, Leisure & Entertainment", "Hotel, Gaming & Leisure", 7),
    ("Packaging & Containers", "Containers, Packaging & Glass", 6),
    ("Retail", "Retail", 5),
    ("Automobiles", "Automotive", 4),
    ("Transportation", "Transportation: Cargo", 4),
    ("Insurance", "Banking, Finance, Insurance & Real Estate", 5),
    ("Utilities (Power)", "Utilities: Electric", 2),
]
COUNTRIES = [("France", "SAS", 22), ("Germany", "GmbH", 17), ("Netherlands", "B.V.", 14), ("United Kingdom", "Ltd", 11),
             ("Spain", "S.L.U.", 8), ("Italy", "S.p.A.", 7), ("Luxembourg", "S.a r.l.", 7), ("Sweden", "AB", 5),
             ("Belgium", "NV", 3), ("Denmark", "ApS", 2), ("Finland", "Oy", 2), ("Ireland", "Limited", 2)]
FIRST = ["Bra", "Cor", "Dal", "Fen", "Gal", "Hal", "Ist", "Jor", "Kel", "Lun", "Mar", "Nor", "Ost", "Pel", "Quin",
         "Ros", "Sel", "Tor", "Ulm", "Val", "Wex", "Yar", "Zen", "Aur", "Bel", "Cal", "Dor", "Elv", "Fal", "Ger"]
SECOND = ["vane", "brook", "more", "stead", "wick", "holt", "mere", "dale", "field", "gate", "stone", "ford",
          "haven", "crest", "wood", "mark", "ley", "ton", "ridge", "vale"]
KINDS = ["Bidco", "Holding", "Midco", "Finco", "Topco", "Group"]

MOODYS_TO_FITCH = {"Ba2": "BB", "Ba3": "BB-", "B1": "B+", "B2": "B", "B3": "B-", "Caa1": "CCC+", "Caa2": "CCC", "Caa3": "CCC-"}
RATING_MIX = [("Ba2", 0.010), ("Ba3", 0.030), ("B1", 0.240), ("B2", 0.380), ("B3", 0.2905), ("Caa1", 0.036), ("Caa2", 0.010), ("Caa3", 0.0035)]
MARGIN_RANGE = {"Ba2": (3.25, 3.75), "Ba3": (3.50, 3.75), "B1": (3.625, 4.25), "B2": (3.75, 4.875), "B3": (4.00, 5.375),
                "Caa1": (4.50, 5.75), "Caa2": (4.75, 6.25), "Caa3": (5.25, 6.75)}
TARGET_CAA, TARGET_WARF = 0.0495, 2860
OPENING_PAR = 293.6e6
PRICE_RANGE = {"Ba2": (99.75, 100.75), "Ba3": (99.50, 100.50), "B1": (99.00, 100.50), "B2": (98.25, 100.25),
               "B3": (95.00, 99.50), "Caa1": (84.00, 93.00), "Caa2": (74.00, 86.00), "Caa3": (60.00, 72.00)}
PRICE_DATES = [D(2025, 1, 3), D(2025, 1, 31), D(2025, 2, 28), D(2025, 4, 3)]


def names(n: int) -> list[str]:
    seen, out = set(), []
    while len(out) < n:
        root = rng.choice(FIRST) + rng.choice(SECOND)
        if root in seen:
            continue
        seen.add(root)
        out.append(root)
    return out


def write(name: str, rows: list[dict], fields: list[str] | None = None) -> None:
    fields = fields or list(rows[0].keys())
    with open(OUT / name, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in fields})


def iso(d):
    return d.isoformat() if d else ""


# ---------------------------------------------------------------------------
# Borrowers and their loans

def build_obligors() -> list[dict]:
    countries = [c for c, _, w in COUNTRIES for _ in range(w)]
    roots = names(150)
    obligors, k = [], 0
    for fitch, moodys, count in INDUSTRIES:
        for _ in range(count):
            country = countries[k % len(countries)] if k < len(countries) else rng.choice([c for c, _, _ in COUNTRIES])
            suffix = next(s for c, s, _ in COUNTRIES if c == country)
            obligors.append({"obligor_id": f"O{k + 1:03d}", "obligor": f"{roots[k]} {rng.choice(KINDS)} {suffix}",
                             "fitch_industry": fitch, "moodys_industry": moodys, "country": country})
            k += 1
    order = rng.permutation(len(obligors))
    sizes = np.clip(rng.lognormal(np.log(1.78e6), 0.32, len(obligors)), 0.8e6, 3.4e6)
    big = [0, 1, 19, 20, 34, 35, 47, 58, 68, 77]  # healthcare, services and tech x2; chemicals, telecom, media, food
    for i, idx in enumerate(big):
        sizes[idx] = [6.12e6, 5.85e6, 5.70e6, 5.60e6, 5.45e6, 5.35e6, 5.25e6, 5.10e6, 5.00e6, 4.95e6][i]
    for o, size in zip(obligors, sizes):
        o["size"] = round(float(size) / 5e4) * 5e4
    # Ratings by par: assign in a random order until each grade's share is reached.
    total = sum(o["size"] for o in obligors)
    targets = [(r, share * total) for r, share in RATING_MIX]
    running, j = 0.0, 0
    cum = np.cumsum([t for _, t in targets])
    for idx in order:
        o = obligors[idx]
        while j < len(cum) - 1 and running >= cum[j]:
            j += 1
        o["moodys_dpr"] = targets[j][0]
        running += o["size"]
    return obligors


def roll_for(k: int) -> tuple[str, int, int, D]:
    """Tenor, frequency, roll day and the start of the period running on 4 January."""
    pick = k % 10
    if pick < 3:
        return "1M", 1, 31, D(2024, 12, 31)
    if pick < 5:
        return "3M", 3, 31, D(2024, 10, 31)
    if pick < 7:
        return "3M", 3, 31, D(2024, 11, 29)
    if pick < 9:
        return "3M", 3, 31, D(2024, 12, 31)
    return "3M", 3, 15, [D(2024, 10, 15), D(2024, 11, 15), D(2024, 12, 16)][k % 3]


def _role_ids(roles: dict) -> set[str]:
    return {r for v in roles.values() for r in (v if isinstance(v, list) else [v])}


def build_positions(obligors: list[dict]) -> tuple[list[dict], dict]:
    positions, roles = [], {}
    by_rating = {}
    for o in obligors:
        by_rating.setdefault(o["moodys_dpr"], []).append(o)

    def loan(o, k, **kw):
        tenor, freq, roll, start = roll_for(k)
        dpr = o["moodys_dpr"]
        lo, hi = MARGIN_RANGE[dpr]
        notch_up = dpr in ("B2", "B3") and rng.random() < 0.14
        fitch = MOODYS_TO_FITCH[dpr]
        if dpr == "B2" and rng.random() < 0.10:
            fitch = "B-"
        if dpr == "B3" and rng.random() < 0.35:
            fitch = "B"
        rr = rng.choice(["", "", "", "RR3", "RR3", "RR2", "RR4"], p=[0.25, 0.25, 0.25, 0.10, 0.07, 0.04, 0.04])
        row = {
            "position_id": f"P{len(positions) + 1:03d}", "obligor_id": o["obligor_id"], "obligor": o["obligor"],
            "facility": "Term Loan B", "asset_type": "senior_secured_loan", "rate_type": "floating", "currency": "EUR",
            "opening_par": o["size"], "commitment": "", "margin": round(float(rng.uniform(lo, hi)) * 8) / 800,
            "floor": "0", "tenor": tenor, "frequency": freq, "roll_day": roll, "period_start": start.isoformat(),
            "coupon": "", "commitment_fee": "",
            "maturity": D(2028, 3, 31) + dt.timedelta(days=int(rng.integers(0, 1270))),
            "moodys_dpr": dpr, "moodys_rating": ("B2" if dpr == "B3" else "B1") if notch_up else dpr,
            "fitch_rating": fitch, "fitch_recovery_rating": rr, "country": o["country"],
            "fitch_industry": o["fitch_industry"], "moodys_industry": o["moodys_industry"],
            "cov_lite": "no", "discount": "no", "revolving": "no",
            "purchase_price": round(float(rng.uniform(97.0, 100.0)) * 4) / 400,
        }
        row.update(kw)
        positions.append(row)
        return row

    for k, o in enumerate(obligors):
        loan(o, k)
    # Roles for the quarter's events, chosen by rating and size.
    caa1 = [p for p in positions if p["moodys_dpr"] == "Caa1"]
    w = caa1[0]
    w.update(opening_par=2.0e6, tenor="1M", frequency=1, roll_day=31, period_start="2024-12-31", margin=0.0500,
             fitch_rating="CCC+", fitch_recovery_rating="")
    roles["default"] = w["position_id"]
    b3 = [p for p in positions if p["moodys_dpr"] == "B3" and p["moodys_rating"] == "B3" and p["position_id"] != w["position_id"]]
    z = b3[0]
    z.update(opening_par=3.10e6, fitch_rating="B-", fitch_recovery_rating="")
    roles["downgrade"] = z["position_id"]
    b2 = [p for p in positions if p["moodys_dpr"] == "B2" and p["tenor"] == "3M" and p["roll_day"] == 31]
    roles["exit"] = b2[0]["position_id"]
    b2[0].update(opening_par=2.5e6, period_start="2024-12-31")
    roles["timing"] = b2[1]["position_id"]
    b2[1].update(period_start="2024-10-31")
    roles["duplicate"] = b2[2]["position_id"]
    b2[2].update(period_start="2024-11-29")
    roles["amendment"] = b2[3]["position_id"]
    b2[3].update(opening_par=3.0e6, tenor="1M", frequency=1, period_start="2024-12-31", maturity=D(2028, 6, 30))
    b1 = [p for p in positions if p["moodys_dpr"] == "B1"]
    roles["ratchet"] = b1[0]["position_id"]
    b1[0].update(tenor="1M", frequency=1, roll_day=3, period_start="2025-01-03", margin=0.0350)
    roles["day_count"] = b1[1]["position_id"]
    b1[1].update(tenor="3M", frequency=3, roll_day=3, period_start="2024-12-03")
    high = sorted([p for p in positions if p["moodys_dpr"] == "B3" and p["position_id"] not in roles.values()],
                  key=lambda p: -p["margin"])
    roles["prepayment"] = high[0]["position_id"]
    high[0].update(opening_par=3.5e6, margin=0.0525, period_start="2024-12-31", tenor="3M", frequency=3, roll_day=31)
    taken = set(roles.values())
    reprice = sorted([p for p in positions if p["moodys_dpr"] in ("B1", "B2") and p["margin"] >= 0.0425
                      and p["position_id"] not in taken and (p["tenor"] == "1M" or p["period_start"] in ("2024-11-29", "2024-12-31"))],
                     key=lambda p: -p["opening_par"])[:12]
    roles["repricings"] = [p["position_id"] for p in reprice]
    for p in [p for p in positions if p["position_id"] not in taken][10:12]:
        p["cov_lite"] = "yes"

    # Amortizing term loans A beside two borrowers' term loans B.
    for n, owner in enumerate([b1[2], b1[3]]):
        row = dict(owner)
        row.update(position_id=f"P{len(positions) + 1:03d}", facility="Term Loan A", opening_par=[1.2e6, 0.8e6][n],
                   tenor="3M", frequency=3, roll_day=31, period_start=["2024-10-31", "2024-12-31"][n],
                   margin=owner["margin"] - 0.0050, maturity=D(2027, 12, 31))
        positions.append(row)
        roles[f"tla{n + 1}"] = row["position_id"]
    # A revolving credit facility beside one borrower's term loan B.
    owner = b1[4]
    rcf = dict(owner)
    rcf.update(position_id=f"P{len(positions) + 1:03d}", facility="Revolving Credit Facility", opening_par=3.0e5,
               commitment=1.0e6, revolving="yes", tenor="1M", frequency=1, roll_day=31, period_start="2024-12-31",
               margin=owner["margin"], commitment_fee=round(owner["margin"] * 0.35, 6), maturity=D(2029, 6, 30))
    positions.append(rcf)
    roles["revolver"] = rcf["position_id"]
    # Bonds: one fixed rate and two floating rate notes.
    used = _role_ids(roles) | {p["position_id"] for p in positions if p["cov_lite"] == "yes"}
    bonds = [p for p in positions if p["moodys_dpr"] in ("B1", "B2") and p["position_id"] not in used
             and p["facility"] == "Term Loan B"][20:23]
    for n, p in enumerate(bonds):
        if n == 0:
            p.update(facility="5.875% Senior Secured Notes 2029", asset_type="senior_secured_bond", rate_type="fixed",
                     opening_par=2.0e6, margin="", floor="none", tenor="", frequency=6, roll_day=15, period_start="2024-11-15",
                     coupon=0.05875, maturity=D(2029, 5, 15), fitch_recovery_rating="")
        else:
            p.update(facility=f"Senior Secured Floating Rate Notes 203{n}", asset_type="senior_secured_bond", opening_par=2.5e6,
                     margin=[0.0400, 0.04375][n - 1], floor="0", tenor="3M", frequency=3, roll_day=15,
                     period_start="2024-10-15", maturity=D(2030 + n, 7, 15), fitch_recovery_rating="")
    # Positions bought during the quarter.
    new = [
        ("Term Loan B", 3.0e6, 0.0350, "B2", "Healthcare & Pharmaceuticals", "Germany", "2024-12-31", 31, "3M", 3),
        ("Term Loan B", 4.0e6, 0.0375, "B2", "Business Services", "France", "2025-01-31", 31, "1M", 1),
        ("Term Loan B", 5.0e6, 0.0350, "B1", "Chemicals", "Netherlands", "2025-03-31", 31, "3M", 3),
        ("6.25% Senior Secured Notes 2030", 2.0e6, None, "B2", "Packaging & Containers", "Italy", "2024-09-15", 15, "", 6),
    ]
    extra = names(170)[-6:]
    suffix = {c: s for c, s, _ in COUNTRIES}
    for n, (facility, par, margin, dpr, fitch_ind, country, start, roll, tenor, freq) in enumerate(new):
        moodys_ind = next(m for f, m, _ in INDUSTRIES if f == fitch_ind)
        bond = margin is None
        positions.append({
            "position_id": f"P{len(positions) + 1:03d}", "obligor_id": f"O{len(obligors) + n + 1:03d}",
            "obligor": f"{extra[n]} {['Bidco', 'Holding', 'Topco', 'Finco'][n]} {suffix[country]}", "facility": facility,
            "asset_type": "senior_secured_bond" if bond else "senior_secured_loan", "rate_type": "fixed" if bond else "floating",
            "currency": "EUR", "opening_par": 0.0, "commitment": "", "margin": "" if bond else margin,
            "floor": "none" if bond else "0", "tenor": tenor, "frequency": freq, "roll_day": roll, "period_start": start,
            "coupon": 0.0625 if bond else "", "commitment_fee": "", "maturity": [D(2031, 1, 31), D(2031, 6, 30), D(2031, 9, 30), D(2030, 9, 15)][n],
            "moodys_dpr": dpr, "moodys_rating": dpr, "fitch_rating": MOODYS_TO_FITCH[dpr], "fitch_recovery_rating": "",
            "country": country, "fitch_industry": fitch_ind, "moodys_industry": moodys_ind, "cov_lite": "no",
            "discount": "no", "revolving": "no", "purchase_price": [0.995, 0.9875, 0.99, 1.01][n],
        })
        roles[f"new{n + 1}"] = positions[-1]["position_id"]
    calibrate(positions, roles)
    # Scale the ordinary term loans so the book opens at its target par.
    fixed_ids = _role_ids(roles)
    free = [p for p in positions if p["position_id"] not in fixed_ids and p["facility"] == "Term Loan B" and p["opening_par"] > 0]
    other = sum(p["opening_par"] for p in positions if p not in free)
    factor = (OPENING_PAR - other) / sum(p["opening_par"] for p in free)
    for p in free:
        p["opening_par"] = round(p["opening_par"] * factor / 5e4) * 5e4
    for p in positions:
        p["maturity"] = iso(p["maturity"]) if isinstance(p["maturity"], D) else p["maturity"]
    return positions, roles


FACTORS = {"Ba2": 1350, "Ba3": 1766, "B1": 2220, "B2": 2720, "B3": 3490, "Caa1": 4770, "Caa2": 6500, "Caa3": 8070}


def calibrate(positions: list[dict], roles: dict) -> None:
    """Move borrowers between rating grades until the opening book has the
    target Caa share and WARF. Borrowers with a part in the quarter's events
    keep their ratings."""
    fixed = _role_ids(roles)
    held = [p for p in positions if p["opening_par"] > 0]
    by_obligor: dict[str, list[dict]] = {}
    for p in held:
        by_obligor.setdefault(p["obligor_id"], []).append(p)
    free = [o for o, ps in by_obligor.items() if not any(p["position_id"] in fixed for p in ps)]
    total = sum(p["opening_par"] for p in held)

    def caa_share():
        return sum(p["opening_par"] for p in held if p["moodys_rating"].startswith("Caa")) / total

    def warf():
        return sum(p["opening_par"] * FACTORS[p["moodys_dpr"]] for p in held) / total

    def regrade(o, dpr, fitch):
        for p in by_obligor[o]:
            p.update(moodys_dpr=dpr, moodys_rating=dpr, fitch_rating=fitch)
            lo, hi = MARGIN_RANGE[dpr]
            if p["rate_type"] == "floating":
                p["margin"] = round(float(rng.uniform(lo, hi)) * 8) / 800

    candidates = [o for o in free if by_obligor[o][0]["moodys_dpr"] == "B3"]
    k = 0
    while caa_share() < TARGET_CAA - 0.001 and k < len(candidates):
        regrade(candidates[k], ["Caa1", "Caa2", "Caa1"][k % 3], ["CCC+", "CCC", "CCC+"][k % 3])
        k += 1
    b2 = [o for o in free if by_obligor[o][0]["moodys_dpr"] == "B2"]
    b3 = [o for o in free if by_obligor[o][0]["moodys_dpr"] == "B3"]
    while warf() < TARGET_WARF - 8 and b2:
        regrade(b2.pop(), "B3", "B-" if rng.random() < 0.65 else "B")
    while warf() > TARGET_WARF + 8 and b3:
        regrade(b3.pop(), "B2", "B")
    # One small B3 name that Fitch rates CCC+.
    small = [o for o in free if by_obligor[o][0]["moodys_dpr"] == "B3" and sum(p["opening_par"] for p in by_obligor[o]) < 1.6e6]
    for p in by_obligor[small[0]]:
        p["fitch_rating"] = "CCC+"


# ---------------------------------------------------------------------------
# Prices, trades, rating actions and expenses

def build_prices(positions, roles) -> list[dict]:
    rows = []
    for p in positions:
        lo, hi = PRICE_RANGE[p["moodys_dpr"]]
        price = float(rng.uniform(lo, hi))
        if p["asset_type"] == "senior_secured_bond":
            price = float(rng.uniform(98.5, 101.5))
        for k, d in enumerate(PRICE_DATES):
            if k:
                price += float(rng.normal(0.05, 0.25))
            value = price
            if p["position_id"] == roles["downgrade"] and d >= D(2025, 2, 28):
                value = 88.25 if d < D(2025, 4, 1) else 87.50
            if p["position_id"] == roles["default"]:
                value = [84.00, 82.50, 45.00, 41.00][k]
            if p["opening_par"] == 0 and d == PRICE_DATES[0]:
                continue
            rows.append({"date": d.isoformat(), "position_id": p["position_id"], "price": f"{min(value, 101.75) / 100:.4f}"})
    return rows


def build_trades(roles) -> list[dict]:
    return [
        {"trade_id": "T01", "trade_date": "2025-01-06", "side": "buy", "position_id": roles["new1"], "par": 3.0e6, "price": 0.995,
         "kind": "par", "settle_date": "2025-01-17", "counterparty": "Dealer 1"},
        {"trade_id": "T02", "trade_date": "2025-01-13", "side": "sell", "position_id": roles["exit"], "par": 2.5e6, "price": 1.0025,
         "kind": "par", "settle_date": "2025-02-03", "counterparty": "Dealer 2"},
        {"trade_id": "T03", "trade_date": "2025-02-04", "side": "buy", "position_id": roles["new4"], "par": 2.0e6, "price": 1.01,
         "kind": "bond", "settle_date": "2025-02-06", "counterparty": "Dealer 3"},
        {"trade_id": "T04", "trade_date": "2025-02-20", "side": "buy", "position_id": roles["new2"], "par": 4.0e6, "price": 0.9875,
         "kind": "par", "settle_date": "2025-03-14", "counterparty": "Dealer 1"},
        {"trade_id": "T05", "trade_date": "2025-03-12", "side": "sell", "position_id": roles["default"], "par": 2.0e6, "price": 0.41,
         "kind": "distressed", "settle_date": "", "counterparty": "Dealer 4"},
        {"trade_id": "T06", "trade_date": "2025-03-27", "side": "buy", "position_id": roles["new3"], "par": 5.0e6, "price": 0.99,
         "kind": "par", "settle_date": "", "counterparty": "Dealer 2"},
    ]


def build_rating_actions(positions, roles) -> list[dict]:
    pos = {p["position_id"]: p for p in positions}
    z, w = pos[roles["downgrade"]], pos[roles["default"]]
    return [
        {"date": "2025-02-18", "obligor_id": z["obligor_id"], "moodys_dpr": "Caa2", "moodys_rating": "Caa2", "fitch_rating": "CCC",
         "reason": "Downgraded by Moody's and Fitch on weak results and tight liquidity"},
        {"date": "2025-03-04", "obligor_id": w["obligor_id"], "moodys_dpr": "Ca", "moodys_rating": "Ca", "fitch_rating": "C",
         "reason": "Downgraded after the missed interest payment"},
    ]


def build_expenses() -> list[dict]:
    rows = [
        ("I01", "2025-02-07", "2025-02-10", "Moody's", "admin_b", 22500.00, "Annual surveillance fee"),
        ("I02", "2025-02-07", "2025-02-10", "Fitch", "admin_b", 18750.00, "Annual surveillance fee"),
        ("I03", "2025-04-03", "", "Trustee", "trustee", 3125.00, "Quarterly trustee fee"),
        ("I04", "2025-04-03", "", "Collateral administrator", "admin_a", 24500.00, "Quarterly fee"),
        ("I05", "2025-04-03", "", "Account bank and custodian", "admin_a", 4250.00, "Quarterly fee"),
        ("I06", "2025-04-03", "", "Paying agent and registrar", "admin_a", 2100.00, "Quarterly fee"),
        ("I07", "2025-04-03", "", "Euronext Dublin", "admin_a", 1150.00, "Listing fee"),
        ("I08", "2025-04-03", "", "Corporate services provider", "admin_a", 7800.00, "Quarterly fee"),
        ("I09", "2025-04-03", "", "Auditors", "admin_b", 16500.00, "Interim audit work"),
        ("I10", "2025-04-03", "", "Legal counsel", "admin_b", 38000.00, "Advice on the default and the amendment"),
        ("I11", "2025-04-03", "", "Investment manager", "admin_b", 3400.00, "Expenses recharged"),
        ("I12", "2025-04-03", "", "Tax data provider", "admin_b", 2500.00, "Noteholder tax reporting"),
        ("I13", "2025-04-03", "", "Reporting agent", "admin_c", 3800.00, "Securitisation Regulation reporting"),
        ("I14", "2025-04-03", "", "Irish Revenue", "tax", 11875.00, "Corporation tax"),
    ]
    return [{"invoice_id": i, "invoice_date": d, "paid_date": p, "payee": who, "kind": k, "amount": a, "description": t}
            for i, d, p, who, k, a, t in rows]


# ---------------------------------------------------------------------------
# Agent notices

def build_notices(positions, roles) -> list[dict]:
    """Every notice the agents send in the quarter. Two of them carry the
    agents' own mistakes: a margin step-up the rate set notice missed, and an
    interest figure on the wrong day count."""
    rows = []
    blank = {k: "" for k in ("effective_date", "period_start", "period_end", "base_rate", "margin", "rate", "amount",
                             "payment_date", "new_maturity", "detail")}

    def add(date, pid, kind, **kw):
        row = {"notice_id": "", "notice_date": iso(date), "position_id": pid, "kind": kind, **blank}
        row.update({k: iso(v) if isinstance(v, D) else v for k, v in kw.items()})
        rows.append(row)

    # Margin changes: six repricings, the ratchet and the amendment.
    pos = {p["position_id"]: p for p in positions}
    reprice_starts = []
    for n, pid in enumerate(roles["repricings"]):
        p = pos[pid]
        cut = [0.0075, 0.0050, 0.0075, 0.0100, 0.0050, 0.0075, 0.0075, 0.0050, 0.0100, 0.0075, 0.0050, 0.0075][n]
        start = _next_start(p, D(2025, 1, 20) + dt.timedelta(days=5 * n))
        reprice_starts.append((pid, start))
        add(start - dt.timedelta(days=10), pid, "margin_change", effective_date=start, margin=round(float(p["margin"]) - cut, 6),
            detail=f"Repricing: margin cut by {cut * 10000:.0f}bp from the interest period starting {start:%d %b %Y}")
    add(D(2025, 1, 24), roles["ratchet"], "margin_change", effective_date=D(2025, 2, 3), margin=0.0375,
        detail="Margin ratchet: leverage above 5.0x in the compliance certificate, margin up 25bp")
    amend = pos[roles["amendment"]]
    add(D(2025, 1, 31), roles["amendment"], "amendment", effective_date=D(2025, 2, 28), margin=round(float(amend["margin"]) + 0.0025, 6),
        new_maturity=D(2030, 6, 30), amount=cents(0.0025 * 3.0e6), payment_date=D(2025, 1, 29),
        detail="Amend and extend: maturity to 30 Jun 2030, margin up 25bp, consent fee of 0.25%")
    # The revolver drawing, a scheduled repayment, a prepayment and the default.
    add(D(2025, 2, 21), roles["revolver"], "drawdown", effective_date=D(2025, 2, 28), amount=4.0e5,
        detail="Drawing of 400,000 for working capital")
    add(D(2025, 1, 27), roles["tla1"], "repayment", effective_date=D(2025, 1, 31), payment_date=D(2025, 1, 31), amount=1.5e5,
        detail="Scheduled repayment")
    add(D(2025, 3, 26), roles["tla2"], "repayment", effective_date=D(2025, 3, 31), payment_date=D(2025, 3, 31), amount=1.0e5,
        detail="Scheduled repayment")
    add(D(2025, 3, 24), roles["prepayment"], "repayment", effective_date=D(2025, 3, 31), payment_date=D(2025, 3, 31), amount=3.5e6,
        detail="Voluntary prepayment in full at par")
    add(D(2025, 2, 28), roles["default"], "default", effective_date=D(2025, 2, 28),
        detail="The borrower did not pay the interest due on 28 Feb 2025; the lenders have reserved their rights")
    add(D(2025, 3, 26), roles["revolver"], "commitment_fee", period_start=D(2024, 12, 31), period_end=D(2025, 3, 31),
        payment_date=D(2025, 3, 31), amount=0.0, detail="Commitment fee on the undrawn amount")
    rows.sort(key=lambda r: (r["notice_date"], r["position_id"], r["kind"]))
    return rows


def _next_start(p: dict, after: D) -> D:
    """The first interest period start on or after a date."""
    start = D.fromisoformat(p["period_start"])
    months, roll = int(p["frequency"]), int(p["roll_day"])
    k = 0
    while True:
        u = add_months(D(start.year, start.month, 1), k * months)
        last = (add_months(D(u.year, u.month, 1), 1) - dt.timedelta(days=1)).day
        d = LMA.modified_following(D(u.year, u.month, min(roll, last)))
        if d >= after and k > 0:
            return d
        k += 1


def add_rate_and_interest_notices(rows: list[dict], roles) -> list[dict]:
    """Rate set notices for every period that starts in the quarter (and for
    the running period when a purchase settles), and a payment notice three
    business days before every payment."""
    write("notices.csv", rows)
    book = load_book(OUT)
    out = list(rows)
    blank = {k: "" for k in ("effective_date", "period_start", "period_end", "base_rate", "margin", "rate", "amount",
                             "payment_date", "new_maturity", "detail")}
    settles = {t.position_id: t.settle_date for t in book.trades.itertuples() if t.side == "buy" and t.settle_date}
    for pid in book.positions.index:
        pos = book.positions.loc[pid]
        for period in book.periods(pid, END, LMA):
            joined = settles.get(pid)
            floating = pos["rate_type"] == "floating"
            starts_here = START <= period.start <= END and book.funded(pid, period.start) > 0
            joins_here = joined is not None and period.start < joined < period.end
            if floating and (starts_here or joins_here):
                base = book.base_rate(pid, period, EURIBOR)
                margin = book.margin(pid, period.start)
                if pid == roles["ratchet"] and period.start == D(2025, 2, 3):
                    margin = 0.0350  # the agent missed its own ratchet notice
                out.append({"notice_id": "", "notice_date": (period.fixing if starts_here else joined).isoformat(),
                            "position_id": pid, "kind": "rate_set", **blank, "period_start": period.start.isoformat(),
                            "period_end": period.end.isoformat(), "base_rate": f"{base:.9f}", "margin": f"{margin:.6f}",
                            "rate": f"{base + margin:.9f}", "payment_date": period.pay.isoformat()})
            if START <= period.pay <= END and not book.is_defaulted(pid, period.pay):
                calc = book.interest(pid, period, EURIBOR)
                amount = cents(calc["amount"])
                if amount <= 0:
                    continue
                if pid == roles["ratchet"] and period.start == D(2025, 2, 3):
                    amount = cents(calc["par_days"] * (calc["rate"] - 0.0025) / 360)
                if pid == roles["day_count"] and period.pay == D(2025, 3, 3):
                    amount = cents(calc["par_days"] * calc["rate"] / 365)
                out.append({"notice_id": "", "notice_date": LMA.add(period.pay, -3).isoformat(), "position_id": pid,
                            "kind": "interest", **blank, "period_start": period.start.isoformat(),
                            "period_end": period.end.isoformat(), "amount": f"{amount:.2f}", "payment_date": period.pay.isoformat()})
    for r in out:
        if r["kind"] == "commitment_fee":
            n = next(x for x in book.notices.itertuples() if x.kind == "commitment_fee")
            r["amount"] = f"{cents(commitment_fee(book, n, LMA)):.2f}"
    out.sort(key=lambda r: (r["notice_date"], r["position_id"], r["kind"]))
    for k, r in enumerate(out):
        r["notice_id"] = f"N{k + 1:04d}"
    return out


# ---------------------------------------------------------------------------
# The bank statement, with the planted errors

def build_statement(roles) -> tuple[list[dict], list[dict]]:
    book = load_book(OUT)
    items = expected_items(book, EURIBOR, LMA, START, END, FIRST_PD, DEAL)
    notices = book.notices.set_index("notice_id")
    lines, planted = [], []
    for i in items:
        if i.canceled is not None and i.canceled <= i.value_date:
            continue
        lines.append({"account": i.account, "value_date": i.value_date, "amount": i.amount, "ref": i.ref, "narrative": i.description})

    def find(ref, account=None):
        hits = [l for l in lines if l["ref"] == ref and (account is None or l["account"] == account)]
        assert hits, ref
        return hits[0]

    def interest_ref(pid, pay):
        n = notices[(notices["kind"] == "interest") & (notices["position_id"] == pid) & (notices["payment_date"] == pay)]
        return n.index[0]

    def plant(category, account, ref, since, amount, status, what):
        planted.append({"break_id": f"B{len(planted) + 1:02d}", "category": category, "account": account, "ref": ref,
                        "value_date": iso(since), "amount": f"{amount:.2f}", "status": status, "what": what})

    # B01 timing: interest due Friday 31 January arrives Tuesday 4 February.
    ref = interest_ref(roles["timing"], D(2025, 1, 31))
    line = find(ref)
    line["value_date"] = D(2025, 2, 4)
    plant("timing", "interest", ref, D(2025, 1, 31), -line["amount"], "cleared", "Agent paid one business day late")
    # B02 misallocation: the scheduled repayment on 31 January lands in the Interest Account.
    rep = notices[(notices["kind"] == "repayment") & (notices["position_id"] == roles["tla1"])].index[0]
    line = find(rep)
    line["account"] = "interest"
    lines.append({"account": "interest", "value_date": D(2025, 2, 4), "amount": -line["amount"], "ref": rep, "narrative": "Correction: moved to the Principal Account"})
    lines.append({"account": "principal", "value_date": D(2025, 2, 4), "amount": line["amount"], "ref": rep, "narrative": "Correction: moved from the Interest Account"})
    plant("misallocation", "interest", rep, D(2025, 1, 31), line["amount"], "cleared", "Repayment credited to the Interest Account")
    # B03 unidentified, then identified: the consent fee arrives two days before the notice.
    fee = notices[notices["kind"] == "amendment"].index[0]
    plant("unidentified", "interest", fee, D(2025, 1, 29), find(fee)["amount"], "cleared", "Consent fee received before the notice")
    # B04 unidentified: a receipt with no reference.
    lines.append({"account": "interest", "value_date": D(2025, 2, 12), "amount": 1875.00, "ref": "", "narrative": "PAYMENT REF MISSING"})
    plant("unidentified", "interest", "", D(2025, 2, 12), 1875.00, "open", "Receipt with no reference")
    # B05 duplicate: an interest payment posted twice, reversed three business days later.
    ref = interest_ref(roles["duplicate"], D(2025, 2, 28))
    line = find(ref)
    lines.append(dict(line))
    lines.append({"account": "interest", "value_date": D(2025, 3, 5), "amount": -line["amount"], "ref": ref, "narrative": "Reversal of duplicate credit"})
    plant("duplicate", "interest", ref, D(2025, 2, 28), line["amount"], "cleared", "Payment posted twice")
    # B06 short payment: the agent pays at the margin before the ratchet, then tops up.
    ref = interest_ref(roles["ratchet"], D(2025, 3, 3))
    line = find(ref)
    agent = float(notices.loc[ref, "amount"])
    short = line["amount"] - agent
    line["amount"] = agent
    lines.append({"account": "interest", "value_date": D(2025, 3, 14), "amount": short, "ref": ref, "narrative": "Interest adjustment: margin ratchet"})
    plant("short payment", "interest", ref, D(2025, 3, 3), -short, "cleared", "Agent missed the margin ratchet")
    # B07 short payment: the agent's Actual/365 figure, still open.
    ref = interest_ref(roles["day_count"], D(2025, 3, 3))
    line = find(ref)
    agent = float(notices.loc[ref, "amount"])
    plant("short payment", "interest", ref, D(2025, 3, 3), agent - line["amount"], "open", "Agent used Actual/365")
    line["amount"] = agent
    # B08 short payment: a delayed purchase settled gross, without netting the compensation.
    line = find("T04", "principal")
    trade_lines = [l for l in lines if l["ref"] == "T04" and l["account"] == "principal"]
    net_comp = -sum(l["amount"] for l in trade_lines if l is not line)
    line["amount"] = line["amount"] - net_comp
    plant("short payment", "principal", "T04", D(2025, 3, 14), -net_comp, "open", "Seller did not net delayed compensation")
    # B09 timing: the revolver commitment fee arrives two business days late.
    fee_ref = notices[notices["kind"] == "commitment_fee"].index[0]
    line = find(fee_ref)
    line["value_date"] = D(2025, 4, 2)
    plant("timing", "interest", fee_ref, D(2025, 3, 31), -line["amount"], "cleared", "Agent paid two business days late")
    # B10 timing: a scheduled repayment due 31 March has not arrived by 3 April.
    rep = notices[(notices["kind"] == "repayment") & (notices["position_id"] == roles["tla2"])].index[0]
    line = find(rep)
    lines.remove(line)
    plant("timing", "principal", rep, D(2025, 3, 31), -line["amount"], "open", "Repayment not received")

    lines.sort(key=lambda l: (l["value_date"], l["account"], l["ref"]))
    for k, l in enumerate(lines):
        l["line_id"] = f"L{k + 1:04d}"
        l["value_date"] = l["value_date"].isoformat()
        l["amount"] = f"{l['amount']:.2f}"
    return lines, planted


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    obligors = build_obligors()
    positions, roles = build_positions(obligors)
    write("positions.csv", positions)
    write("prices.csv", build_prices(positions, roles))
    write("trades.csv", build_trades(roles))
    write("rating_actions.csv", build_rating_actions(positions, roles))
    write("expenses.csv", build_expenses())
    pos = {p["position_id"]: p for p in positions}
    amort = []
    for key, start, step in (("tla1", D(2025, 1, 31), 1.5e5), ("tla2", D(2025, 3, 31), 1.0e5)):
        par, d = pos[roles[key]]["opening_par"], start
        while par > 0.5:
            amount = min(step, par)
            amort.append({"position_id": roles[key], "date": d.isoformat(), "amount": f"{amount:.2f}"})
            par -= amount
            d = add_months(d, 3)
            d = d.replace(day=(add_months(D(d.year, d.month, 1), 1) - dt.timedelta(days=1)).day)
    write("amortization.csv", amort)
    unfunded = float(pos[roles["revolver"]]["commitment"]) - float(pos[roles["revolver"]]["opening_par"])
    write("opening.csv", [
        {"key": "as_of", "value": "2025-01-03", "description": "Close of the Due Period before this one"},
        {"key": "interest_account", "value": "5412388.40", "description": "Interest Proceeds for the 15 January 2025 Payment Date"},
        {"key": "principal_account", "value": "6500000.00", "description": "Principal Proceeds held for reinvestment"},
        {"key": "revolver_account", "value": f"{unfunded:.2f}", "description": "Revolving Reserve Account: the undrawn commitment"},
        {"key": "expense_reserve", "value": "96000.00", "description": "Expense Reserve Account"},
        {"key": "unused_cap_2024_07_15", "value": "18400.00", "description": "Senior Expenses Cap not used on that Payment Date"},
        {"key": "unused_cap_2024_10_15", "value": "9950.00", "description": ""},
        {"key": "unused_cap_2025_01_15", "value": "21300.00", "description": ""},
    ])
    write("sub_distributions.csv", [
        {"date": d, "amount": a} for d, a in [
            ("2023-10-16", 1412000.00), ("2024-01-15", 1305500.00), ("2024-04-15", 1276300.00),
            ("2024-07-15", 1198700.00), ("2024-10-15", 1154200.00), ("2025-01-15", 1089900.00)]])
    proposed_new = {"position_id": "Q01", "obligor": "Proposed borrower Bidco SAS", "facility": "Term Loan B",
                    "par": 0.0, "price": 0.9975, "margin": 0.0425, "moodys_dpr": "B2", "fitch_rating": "B",
                    "fitch_industry": "Computers & Electronics", "moodys_industry": "High Tech Industries",
                    "country": "France", "maturity": "2031-12-31"}
    role_ids = _role_ids(roles)
    high = max((p for p in positions if p["opening_par"] >= 2.5e6 and p["position_id"] not in role_ids
                and p["rate_type"] == "floating" and p["moodys_dpr"] == "B3"), key=lambda p: (p["margin"], p["opening_par"]))
    low = min((p for p in positions if p["opening_par"] >= 2.5e6 and p["position_id"] not in role_ids
               and p["rate_type"] == "floating" and p["moodys_dpr"] in ("B2", "B1")), key=lambda p: (p["margin"], -p["opening_par"]))
    blank = {k: "" for k in proposed_new if k not in ("position_id", "par", "price")}
    write("proposed_trades.csv", [
        {"proposal": "1", "side": "sell", "position_id": high["position_id"], "par": high["opening_par"], "price": 0.995, **blank},
        {"proposal": "1", "side": "buy", **{**proposed_new, "par": high["opening_par"]}},
        {"proposal": "2", "side": "sell", "position_id": low["position_id"], "par": low["opening_par"], "price": 1.0, **blank},
        {"proposal": "2", "side": "buy", **{**proposed_new, "par": low["opening_par"]}},
    ], ["proposal", "side", "position_id", "par", "price", "obligor", "facility", "margin", "moodys_dpr", "fitch_rating",
        "fitch_industry", "moodys_industry", "country", "maturity"])
    notices = build_notices(positions, roles)
    write("statement.csv", [{"line_id": "", "account": "interest", "value_date": "2025-01-14", "amount": "0", "ref": "x", "narrative": ""}])
    write("planted_breaks.csv", [{"break_id": "", "category": "", "account": "", "ref": "", "value_date": "", "amount": "", "status": "", "what": ""}])
    notices = add_rate_and_interest_notices(notices, roles)
    write("notices.csv", notices)
    lines, planted = build_statement(roles)
    write("statement.csv", lines, ["line_id", "account", "value_date", "amount", "ref", "narrative"])
    write("planted_breaks.csv", planted)
    print(f"{len(positions)} positions, {len(notices)} notices, {len(lines)} statement lines, {len(planted)} planted breaks")
    print("roles:", {k: v for k, v in roles.items()})


if __name__ == "__main__":
    main()
