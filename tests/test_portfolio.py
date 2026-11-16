import datetime as dt

import pytest

from clo_admin.dates import calendars
from clo_admin.portfolio import load_book
from clo_admin.rates import Euribor

DEAL, LMA = calendars()
D = dt.date


@pytest.fixture(scope="module")
def book():
    return load_book()


def test_month_end_periods_roll_modified_following(book):
    pid = book.positions.index[(book.positions["frequency"] == "1") & (book.positions["roll_day"] == "31")][0]
    ends = [p.end for p in book.periods(pid, D(2025, 6, 30), LMA)]
    assert ends[:6] == [D(2025, 1, 31), D(2025, 2, 28), D(2025, 3, 31), D(2025, 4, 30), D(2025, 5, 30), D(2025, 6, 30)]


def test_rate_is_the_fixing_month_average_plus_margin(book):
    eur = Euribor.sample()
    pid = book.trades.set_index("trade_id").loc["T01", "position_id"]
    period = next(p for p in book.periods(pid, D(2025, 3, 31), LMA) if p.start <= D(2025, 1, 17) < p.end)
    # Period from 31 Dec 2024, fixed two T2 days earlier on 27 Dec: December's 3M average.
    assert period.fixing == D(2024, 12, 27)
    assert book.rate(pid, period, eur) == pytest.approx(0.028246 + 0.035)


def test_buyer_is_paid_only_for_the_days_it_held_the_loan(book):
    eur = Euribor.sample()
    pid = book.trades.set_index("trade_id").loc["T01", "position_id"]
    period = next(p for p in book.periods(pid, D(2025, 3, 31), LMA) if p.start <= D(2025, 1, 17) < p.end)
    calc = book.interest(pid, period, eur)
    days = (period.end - D(2025, 1, 17)).days          # from the settlement date on 17 January
    assert calc["amount"] == pytest.approx(3_000_000 * book.rate(pid, period, eur) * days / 360)


def test_seller_is_paid_up_to_the_day_before_settlement(book):
    eur = Euribor.sample()
    pid = book.trades.set_index("trade_id").loc["T02", "position_id"]
    period = next(p for p in book.periods(pid, D(2025, 3, 31), LMA) if p.start <= D(2025, 2, 3) < p.end)
    calc = book.interest(pid, period, eur)
    assert calc["amount"] == pytest.approx(2_500_000 * book.rate(pid, period, eur) * (D(2025, 2, 3) - period.start).days / 360)


def test_trade_and_settlement_bases(book):
    pid = book.trades.set_index("trade_id").loc["T06", "position_id"]
    assert book.funded(pid, D(2025, 4, 3), "trade") == 5_000_000
    assert book.funded(pid, D(2025, 4, 3), "settled") == 0.0


def test_revolver_drawing_keeps_the_principal_balance(book):
    pid = book.positions.index[book.positions["revolving"] == "yes"][0]
    assert book.commitment(pid, D(2025, 2, 27)) == book.commitment(pid, D(2025, 2, 28)) == 1_000_000
    assert book.funded(pid, D(2025, 2, 28)) - book.funded(pid, D(2025, 2, 27)) == 400_000


def test_average_life_with_amortization(book):
    pid = book.amortization["position_id"].iloc[0]
    day = D(2025, 4, 3)
    par = book.funded(pid, day)
    maturity = book.maturity(pid, day)
    sched = book.amortization[(book.amortization["position_id"] == pid) & (book.amortization["date"] > day)]
    expected = sum(round((d - day).days / 365, 2) * a for d, a in zip(sched["date"], sched["amount"]))
    expected += round((maturity - day).days / 365, 2) * (par - sched["amount"].sum())
    assert book.average_life(pid, day, maturity, par) == pytest.approx(expected / par)


def test_default_and_margin_changes_come_from_notices(book):
    w = next(iter(book.defaults))
    assert book.defaults[w] == D(2025, 2, 28)
    assert book.is_defaulted(w, D(2025, 2, 28)) and not book.is_defaulted(w, D(2025, 2, 27))
    ratchet = book.notices[book.notices["detail"].str.startswith("Margin ratchet")].iloc[0]
    assert book.margin(ratchet["position_id"], D(2025, 2, 3)) == pytest.approx(0.0375)
    assert book.margin(ratchet["position_id"], D(2025, 2, 2)) == pytest.approx(0.0350)


def test_commitment_fee_on_the_undrawn_amount(book):
    from clo_admin.ledger import commitment_fee

    n = next(x for x in book.notices.itertuples() if x.kind == "commitment_fee")
    rate = float(book.positions.loc[n.position_id, "commitment_fee"])
    # Undrawn 700,000 from 31 December to 27 February (59 days), then 300,000 after
    # the 400,000 drawing on 28 February, to 30 March (31 days).
    expected = (700_000 * 59 + 300_000 * 31) * rate / 360
    assert commitment_fee(book, n, LMA) == pytest.approx(expected)
