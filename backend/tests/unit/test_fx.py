from datetime import date
from decimal import Decimal

import pytest

from myportfolio.domain.fx import StaticFx, rate_before
from myportfolio.domain.money import Currency, Money

D = Decimal
USD, PLN = Currency.USD, Currency.PLN


def fx() -> StaticFx:
    return StaticFx({USD: {date(2026, 11, 26): D("4.0"), date(2026, 11, 27): D("4.1")}})


class TestStaticFx:
    def test_it_returns_the_last_published_rate_on_or_before_the_day(self) -> None:
        rates = fx()
        assert rates.rate_on_or_before(USD, date(2026, 11, 27)) == D("4.1")
        assert rates.rate_on_or_before(USD, date(2026, 11, 29)) == D("4.1")  # weekend
        assert rates.rate_on_or_before(USD, date(2026, 11, 26)) == D("4.0")

    def test_pln_is_always_one(self) -> None:
        assert fx().rate_on_or_before(PLN, date(2000, 1, 1)) == 1

    def test_a_day_before_the_first_rate_is_an_error(self) -> None:
        with pytest.raises(KeyError, match="USD"):
            fx().rate_on_or_before(USD, date(2026, 11, 1))


class TestRateBefore:
    def test_the_rate_of_the_trade_day_itself_is_not_used(self) -> None:
        # Trade on 27.11: the rule takes the last rate *before* that day (26.11).
        assert rate_before(fx(), USD, date(2026, 11, 27)) == D("4.0")

    def test_a_monday_trade_uses_fridays_rate(self) -> None:
        assert rate_before(fx(), USD, date(2026, 11, 30)) == D("4.1")

    def test_pln_needs_no_lookup(self) -> None:
        assert rate_before(fx(), PLN, date(1990, 1, 1)) == 1


def test_money_conversion_helper_multiplies_by_the_rate() -> None:
    from myportfolio.domain.fx import to_pln

    assert to_pln(Money.of("10", USD), D("4.1")) == Money.of("41", PLN)
    assert to_pln(Money.of("10", PLN), D("1")) == Money.of("10", PLN)
