"""LMA secondary loan trades: when they should settle and who owes whom for a delay.

Under the LMA Standard Terms a par trade should settle within ten business
days of the trade date and a distressed trade within twenty. If it settles
later, delayed settlement compensation runs from that date (the Delayed
Settlement Date) to the day it settles:

    interest to the buyer  = par x the loan's rate x delay days / 360
    cost of carry to seller = purchase price amount x average 1M EURIBOR x delay days / 360

The buyer gets the interest it would have earned had the trade settled on
time; the seller gets the funding cost of waiting for its money, averaged
over the delay and floored at zero. The two are netted in the settlement
amount. Distressed trades on defaulted loans trade flat, so their interest
leg is nil and only the cost of carry is paid.

Loans trade without accrued interest: the facility agent pays each lender for
the days it held the loan. Bonds trade with accrued interest, which the buyer
pays on the settlement date and which the deal calls Purchased Accrued
Interest when it is bought with Principal Proceeds (p.154).
"""

from __future__ import annotations

import dataclasses
import datetime as dt

from .dates import Calendar, act_360, days_30_360
from .portfolio import Book
from .rates import Euribor

SETTLEMENT_DAYS = {"par": 10, "distressed": 20, "bond": 2}


def delayed_settlement_date(trade_date: dt.date, kind: str, cal: Calendar) -> dt.date:
    """T+10 business days for par trades, T+20 for distressed (LMA calendar).
    Bonds settle T+2 and carry no delayed compensation."""
    return cal.add(trade_date, SETTLEMENT_DAYS[kind])


def cost_of_carry(amount: float, euribor: Euribor, start: dt.date, end: dt.date) -> float:
    """Funding cost the buyer owes the seller for a late settlement: the
    purchase price amount at one-month EURIBOR averaged over the delay,
    floored at zero, actual days over 360."""
    if end <= start:
        return 0.0
    rate = max(euribor.average("1M", start, end), 0.0)
    return amount * rate * act_360(start, end)


def delay_interest(book: Book, position_id: str, par: float, start: dt.date, end: dt.date,
                   euribor: Euribor, cal: Calendar) -> float:
    """Interest a loan would have paid on par from start to end, day by day at
    the rate of the interest period each day falls in. Nil once the loan has
    defaulted, since nothing is being paid on it."""
    if end <= start:
        return 0.0
    total = 0.0
    periods = book.periods(position_id, end, cal)
    day = start
    while day < end:
        if not book.is_defaulted(position_id, day):
            period = next(p for p in periods if p.start <= day < p.end)
            total += par * book.rate(position_id, period, euribor) / 360
        day += dt.timedelta(days=1)
    return total


def accrued_coupon(book: Book, position_id: str, par: float, settle: dt.date, cal: Calendar) -> float:
    """Accrued interest a bond buyer pays at settlement: coupon x par x
    30/360 days from the last coupon date to the settlement date."""
    pos = book.positions.loc[position_id]
    period = next(p for p in book.periods(position_id, settle, cal) if p.start <= settle < p.end)
    return par * float(pos["coupon"]) * days_30_360(period.start, settle) / 360


@dataclasses.dataclass
class Settlement:
    trade_id: str
    side: str
    kind: str
    delayed_settlement_date: dt.date
    settle_date: dt.date | None
    delay_days: int
    price_amount: float
    accrued: float
    interest_to_buyer: float
    carry_to_seller: float

    @property
    def net_to_buyer(self) -> float:
        """Delayed compensation the seller pays the buyer, net of the cost of carry."""
        return self.interest_to_buyer - self.carry_to_seller

    @property
    def principal_cash(self) -> float:
        """The Issuer's settlement payment, signed: a purchase pays the price and
        any accrued interest less the net delayed compensation it is owed; a
        sale receives the price less the net compensation it owes."""
        if self.side == "buy":
            return -(self.price_amount + self.accrued - self.net_to_buyer)
        return self.price_amount + self.accrued - self.net_to_buyer

    @property
    def interest_transfer(self) -> float:
        """The delayed compensation moved from the Principal Account to the
        Interest Account after settlement: positive when the Issuer bought and
        was compensated, negative when it sold and paid."""
        return self.net_to_buyer if self.side == "buy" else -self.net_to_buyer


def settle(book: Book, trade, euribor: Euribor, cal: Calendar) -> Settlement:
    """Settlement amounts for one row of trades.csv."""
    par, price = float(trade.par), float(trade.price)
    dsd = delayed_settlement_date(trade.trade_date, trade.kind, cal)
    pos = book.positions.loc[trade.position_id]
    bond = pos["asset_type"] == "senior_secured_bond"
    settle_date = trade.settle_date
    accrued = 0.0
    interest = carry = 0.0
    delay = 0
    if settle_date is not None:
        if bond and pos["rate_type"] == "fixed":
            accrued = accrued_coupon(book, trade.position_id, par, settle_date, cal)
        if settle_date > dsd and not bond:
            delay = (settle_date - dsd).days
            interest = delay_interest(book, trade.position_id, par, dsd, settle_date, euribor, cal)
            carry = cost_of_carry(par * price, euribor, dsd, settle_date)
    return Settlement(trade.trade_id, trade.side, trade.kind, dsd, settle_date, delay, par * price,
                      accrued, interest, carry)
