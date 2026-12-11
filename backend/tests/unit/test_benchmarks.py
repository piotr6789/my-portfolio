"""Fetching and storing index levels: only what is due, only from sources that are switched on."""

from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import Engine

from myportfolio.db.benchmarks import load_benchmarks
from myportfolio.domain.money import Currency
from myportfolio.providers.base import DailyClose, PriceSeries, ProviderError
from myportfolio.services.benchmarks import refresh_benchmarks
from tests.market_support import TODAY, buy, instrument, new_database

D = Decimal
NOW = datetime(TODAY.year, TODAY.month, TODAY.day, 12, tzinfo=UTC)
BOUGHT = date(2026, 3, 2)


class Source:
    def __init__(self, error: bool = False) -> None:
        self.asked: list[tuple[str, date]] = []
        self.error = error

    def daily_closes(self, symbol: str, start: date, end: date) -> PriceSeries:
        self.asked.append((symbol, start))
        if self.error:
            raise ProviderError("down")
        return PriceSeries(symbol, (DailyClose(start, D(100)), DailyClose(end, D(110))))


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    engine = new_database(tmp_path, [instrument("AAA.US")], [buy("AAA.US", BOUGHT)])
    yield engine
    engine.dispose()


def test_history_starts_before_the_first_entry_and_is_stored(engine: Engine) -> None:
    yahoo, eodhd = Source(), Source()
    assert refresh_benchmarks(engine, {"yahoo": yahoo, "eodhd": eodhd}, NOW) == ("sp500", "wig")
    assert yahoo.asked == [("^GSPC", BOUGHT - timedelta(days=14))]
    assert eodhd.asked == [("WIG.INDX", BOUGHT - timedelta(days=14))]
    stored = load_benchmarks(engine)
    assert stored["sp500"].currency is Currency.USD
    assert stored["wig"].currency is Currency.PLN
    assert stored["wig"].closes[TODAY] == D(110)


def test_each_index_waits_its_turn_then_asks_only_for_recent_days(engine: Engine) -> None:
    yahoo, eodhd = Source(), Source()
    sources = {"yahoo": yahoo, "eodhd": eodhd}
    refresh_benchmarks(engine, sources, NOW)
    assert refresh_benchmarks(engine, sources, NOW + timedelta(minutes=5)) == ()
    assert refresh_benchmarks(engine, sources, NOW + timedelta(hours=2)) == ("sp500",)
    assert yahoo.asked[-1] == ("^GSPC", TODAY - timedelta(days=7))
    assert len(eodhd.asked) == 1


def test_the_limited_provider_is_asked_once_per_calendar_day(engine: Engine) -> None:
    eodhd = Source()
    midnight = NOW.replace(hour=0)
    for hours in range(48):
        refresh_benchmarks(engine, {"eodhd": eodhd}, midnight + timedelta(hours=hours))
    assert len(eodhd.asked) == 2


def test_a_source_that_is_off_is_not_asked(engine: Engine) -> None:
    assert refresh_benchmarks(engine, {"eodhd": Source()}, NOW) == ("wig",)
    assert set(load_benchmarks(engine)) == {"wig"}


def test_a_failure_is_not_retried_straight_away(engine: Engine) -> None:
    broken = Source(error=True)
    assert refresh_benchmarks(engine, {"eodhd": broken}, NOW) == ()
    refresh_benchmarks(engine, {"eodhd": broken}, NOW + timedelta(minutes=5))
    assert len(broken.asked) == 1
    assert load_benchmarks(engine) == {}


def test_nothing_is_fetched_before_anything_is_imported(tmp_path: Path) -> None:
    empty = new_database(tmp_path, [], [])
    source = Source()
    assert refresh_benchmarks(empty, {"yahoo": source}, NOW) == ()
    assert source.asked == []
    empty.dispose()
