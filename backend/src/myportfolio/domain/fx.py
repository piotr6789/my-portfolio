"""FX policy: which exchange rate applies to which date (docs/03-calculations.md section 1).

Rates are PLN per one unit of a foreign currency (NBP table A). NBP publishes nothing on weekends
and holidays, so a rate is always "the last published rate on or before a day". For cost basis and
realized results the rule is stricter: the last rate strictly *before* the transaction day.

The engine adds up in whatever currency its rates are expressed in. That is zloty, except when the
owner views the portfolio in another currency (``InCurrency``): the ``*_pln`` figures are then in
that currency.
"""

from datetime import date, timedelta
from decimal import Decimal
from typing import Protocol

from myportfolio.domain.money import Currency, Money


class FxRates(Protocol):
    def rate_on_or_before(self, currency: Currency, day: date) -> Decimal:
        """PLN per unit of ``currency``: the last published rate on or before ``day``."""
        ...


def rate_before(fx: FxRates, currency: Currency, day: date) -> Decimal:
    """The rate for a transaction on ``day``: the last one published *before* that day."""
    return fx.rate_on_or_before(currency, day - timedelta(days=1))


def to_pln(amount: Money, rate: Decimal) -> Money:
    """Convert ``amount`` to PLN at ``rate`` (PLN per unit of its currency)."""
    return Money(amount.amount * rate, Currency.PLN)


class StaticFx:
    """In-memory rates, for tests and for adapters over a published rate table."""

    def __init__(self, rates: dict[Currency, dict[date, Decimal]]) -> None:
        self._rates = rates

    def rate_on_or_before(self, currency: Currency, day: date) -> Decimal:
        if currency is Currency.PLN:
            return Decimal(1)
        table = self._rates.get(currency, {})
        eligible = [d for d in table if d <= day]
        if not eligible:
            raise KeyError(f"no {currency.value} rate on or before {day}")
        return table[max(eligible)]


class InCurrency:
    """Rates expressed in ``base`` instead of zloty: each amount is converted through the zloty
    rates of its own day, so results measured in ``base`` do not include its moves against PLN."""

    def __init__(self, rates: FxRates, base: Currency) -> None:
        self._rates = rates
        self._base = base

    def rate_on_or_before(self, currency: Currency, day: date) -> Decimal:
        if currency is self._base:
            return Decimal(1)
        base = self._rates.rate_on_or_before(self._base, day)
        if currency is Currency.PLN:
            return Decimal(1) / base
        return self._rates.rate_on_or_before(currency, day) / base
