"""Today's value uses the current exchange rate; cost basis and history stay on NBP."""

from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import Engine

from myportfolio.db.market import load_snapshot, store_live_fx
from myportfolio.db.session import session_scope
from myportfolio.domain.fx import rate_before
from myportfolio.domain.money import Currency
from myportfolio.providers.base import ProviderError, QuotaExceededError
from myportfolio.services.market_refresh import refresh_live_fx, refresh_quotes
from myportfolio.services.real_context import RealFx
from tests.market_support import FRIDAY, THURSDAY, TODAY, buy, instrument, new_database, snapshot

D = Decimal
USD = Currency.USD


class Quotes:
    def __init__(self, prices: dict[str, Decimal | Exception]) -> None:
        self.prices = prices
        self.calls: list[str] = []

    def latest_price(self, symbol: str) -> Decimal:
        self.calls.append(symbol)
        value = self.prices.get(symbol, ProviderError("unknown"))
        if isinstance(value, Exception):
            raise value
        return value


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    engine = new_database(
        tmp_path,
        instruments=[instrument("ZZZ.US", "USD"), instrument("YYY.DE", "EUR", "eodhd")],
        entries=[
            buy("ZZZ.US", THURSDAY, currency=USD),
            buy("YYY.DE", THURSDAY, currency=Currency.EUR),
        ],
    )
    yield engine
    engine.dispose()


def live_rates(engine: Engine) -> dict[str, tuple[date, Decimal]]:
    with session_scope(engine) as session:
        return load_snapshot(session, complete=False).live_fx


class TestRealFx:
    def fx(self, live_day: date) -> RealFx:
        data = snapshot(
            fx={"USD": {THURSDAY: D("4.00"), FRIDAY: D("4.05")}},
            live_fx={"USD": (live_day, D("4.20"))},
        )
        return RealFx(data, valuation_day=TODAY)

    def test_the_valuation_day_uses_the_current_rate(self) -> None:
        assert self.fx(TODAY).rate_on_or_before(USD, TODAY) == D("4.20")

    def test_earlier_days_keep_the_nbp_rate(self) -> None:
        assert self.fx(TODAY).rate_on_or_before(USD, FRIDAY) == D("4.05")
        assert self.fx(TODAY).rate_on_or_before(USD, THURSDAY) == D("4.00")

    def test_the_cost_of_a_trade_made_today_stays_on_nbp(self) -> None:
        assert rate_before(self.fx(TODAY), USD, TODAY) == D("4.05")

    def test_a_current_rate_older_than_the_last_nbp_table_is_ignored(self) -> None:
        assert self.fx(THURSDAY).rate_on_or_before(USD, TODAY) == D("4.05")

    def test_pln_is_always_one(self) -> None:
        assert self.fx(TODAY).rate_on_or_before(Currency.PLN, TODAY) == D(1)


class TestRefresh:
    def test_a_rate_is_fetched_for_every_foreign_currency_and_stored(self, engine: Engine) -> None:
        quotes = Quotes({"USD/PLN": D("4.13"), "EUR/PLN": D("4.47")})
        assert refresh_live_fx(engine, {"twelvedata": quotes}, TODAY) == ("EUR", "USD")
        assert live_rates(engine) == {"EUR": (TODAY, D("4.47")), "USD": (TODAY, D("4.13"))}

    def test_a_failed_lookup_keeps_the_previous_rate(self, engine: Engine) -> None:
        with session_scope(engine) as session:
            store_live_fx(session, "USD", FRIDAY, D("4.10"))
        quotes = Quotes({"EUR/PLN": D("4.47"), "USD/PLN": ProviderError("x")})
        assert refresh_live_fx(engine, {"twelvedata": quotes}, TODAY) == ("EUR",)
        assert live_rates(engine)["USD"] == (FRIDAY, D("4.10"))

    def test_a_spent_quota_stops_asking(self, engine: Engine) -> None:
        quotes = Quotes({"EUR/PLN": QuotaExceededError("limit"), "USD/PLN": D("4.13")})
        assert refresh_live_fx(engine, {"twelvedata": quotes}, TODAY) == ()
        assert quotes.calls == ["EUR/PLN"]

    def test_without_a_twelve_data_key_nothing_happens(self, engine: Engine) -> None:
        assert refresh_live_fx(engine, {}, TODAY) == ()
        assert live_rates(engine) == {}

    def test_a_european_quote_refresh_updates_the_rates_too(self, engine: Engine) -> None:
        quotes = Quotes({"USD/PLN": D("4.13"), "EUR/PLN": D("4.47")})
        refresh_quotes(engine, {"twelvedata": quotes}, {"eodhd"}, TODAY)
        assert set(live_rates(engine)) == {"EUR", "USD"}
