import datetime as dt
from types import SimpleNamespace

import pytest

from clo_admin.dates import calendars
from clo_admin.portfolio import load_book
from clo_admin.rates import Euribor
from clo_admin.trades import Settlement, cost_of_carry, delayed_settlement_date, settle

DEAL, LMA = calendars()
D = dt.date


def test_delayed_settlement_dates():
    # Par: ten London and T2 days. 13 Jan 2025 + 10 = 27 Jan.
    assert delayed_settlement_date(D(2025, 1, 13), "par", LMA) == D(2025, 1, 27)
    # Distressed: twenty days. 12 Mar 2025 + 20 = 9 Apr (17 Mar is a London day).
    assert delayed_settlement_date(D(2025, 3, 12), "distressed", LMA) == D(2025, 4, 9)


def test_cost_of_carry_by_hand():
    eur = Euribor.sample()
    # 3,950,000 at March's one-month average (2.401%) for 8 days.
    assert cost_of_carry(3_950_000, eur, D(2025, 3, 6), D(2025, 3, 14)) == pytest.approx(3_950_000 * 0.02401 * 8 / 360)
    assert cost_of_carry(1e6, eur, D(2025, 3, 6), D(2025, 3, 6)) == 0.0


def test_settlement_signs():
    buy = Settlement("T", "buy", "par", D(2025, 3, 6), D(2025, 3, 14), 8, 3_950_000, 0.0, 5_000.0, 2_000.0)
    assert buy.net_to_buyer == 3_000.0
    assert buy.principal_cash == -3_947_000.0       # the buyer pays the price less what it is owed
    assert buy.interest_transfer == 3_000.0         # and books the compensation as interest
    sell = Settlement("T", "sell", "par", D(2025, 1, 27), D(2025, 2, 3), 7, 2_506_250, 0.0, 3_000.0, 1_000.0)
    assert sell.principal_cash == 2_504_250.0
    assert sell.interest_transfer == -2_000.0


@pytest.fixture(scope="module")
def book():
    return load_book()


def test_delayed_purchase_in_the_book(book):
    eur = Euribor.sample()
    t = book.trades.set_index("trade_id").loc["T04"]
    s = settle(book, SimpleNamespace(trade_id="T04", **t.to_dict()), eur, LMA)
    assert s.delayed_settlement_date == D(2025, 3, 6)
    assert s.delay_days == 8
    rate = book.rate(t["position_id"], next(p for p in book.periods(t["position_id"], D(2025, 3, 31), LMA)
                                              if p.start <= D(2025, 3, 6) < p.end), eur)
    assert s.interest_to_buyer == pytest.approx(4_000_000 * rate * 8 / 360)
    assert s.carry_to_seller == pytest.approx(3_950_000 * 0.02401 * 8 / 360)


def test_bond_purchase_pays_accrued_interest(book):
    eur = Euribor.sample()
    t = book.trades.set_index("trade_id").loc["T03"]
    s = settle(book, SimpleNamespace(trade_id="T03", **t.to_dict()), eur, LMA)
    # 2,000,000 x 6.25% x 141/360 (30/360 from 15 Sep 2024 to 6 Feb 2025).
    assert s.accrued == pytest.approx(48_958.33, abs=0.005)
    assert s.delay_days == 0


def test_defaulted_loan_trades_flat(book):
    eur = Euribor.sample()
    t = book.trades.set_index("trade_id").loc["T05"]
    s = settle(book, SimpleNamespace(trade_id="T05", **t.to_dict()), eur, LMA)
    assert s.settle_date is None and s.interest_to_buyer == 0.0
