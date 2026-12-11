"""Fetching and storing index levels: only what is due, only from sources that are switched on."""

from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
import respx
from sqlalchemy import Engine

from myportfolio.db.benchmarks import load_benchmarks
from myportfolio.domain.money import Currency
from myportfolio.providers.bankier import URL, BankierClient
from myportfolio.providers.base import DailyClose, PriceSeries, ProviderError
from myportfolio.services.auto_refresh import WARSAW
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


def asked_during_a_week(engine: Engine, source: object) -> list[str]:
    """When the source was called, running every quarter of an hour from Monday afternoon."""
    calls: list[str] = []
    sources = {"eodhd": source}
    refresh_benchmarks(engine, sources, NOW)  # the very first fetch, before the close
    for quarter in range(1, 7 * 24 * 4):
        now = NOW + timedelta(minutes=15 * quarter)
        before = len(source.asked)  # type: ignore[attr-defined]
        refresh_benchmarks(engine, sources, now)
        if len(source.asked) > before:  # type: ignore[attr-defined]
            calls.append(now.astimezone(WARSAW).strftime("%a %H:%M"))
    return calls


def test_wig_is_asked_after_every_gpw_session_and_not_at_weekends(engine: Engine) -> None:
    assert asked_during_a_week(engine, Source()) == [
        f"{day} 17:45" for day in ("Mon", "Tue", "Wed", "Thu", "Fri")
    ]


class NotPublished(Source):
    def daily_closes(self, symbol: str, start: date, end: date) -> PriceSeries:
        self.asked.append((symbol, start))
        return PriceSeries(symbol, (DailyClose(BOUGHT, D(100)),))


def test_a_level_not_published_yet_is_asked_for_once_more(engine: Engine) -> None:
    calls = asked_during_a_week(engine, NotPublished())
    assert calls[:4] == ["Mon 17:45", "Mon 20:45", "Tue 17:45", "Tue 20:45"]
    assert len(calls) == 10


def test_a_session_missed_while_off_is_fetched_at_the_next_start(engine: Engine) -> None:
    eodhd = Source()
    refresh_benchmarks(engine, {"eodhd": eodhd}, NOW)
    assert refresh_benchmarks(engine, {"eodhd": eodhd}, NOW + timedelta(days=1, hours=-4))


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


class Recent:
    """What the free plan gives: only the last month."""

    def daily_closes(self, symbol: str, start: date, end: date) -> PriceSeries:
        days = (TODAY - timedelta(days=30), TODAY)
        return PriceSeries(symbol, tuple(DailyClose(d, D(100)) for d in days))


class Older:
    def __init__(self, level: int = 100, error: bool = False) -> None:
        self.calls = 0
        self.level, self.error = level, error

    def daily_closes(self, symbol: str, start: date, end: date) -> PriceSeries:
        self.calls += 1
        if self.error:
            raise ProviderError("down")
        days = (start, TODAY - timedelta(days=30))
        return PriceSeries(symbol, tuple(DailyClose(d, D(self.level)) for d in days))


def test_older_wig_history_is_added_once(engine: Engine) -> None:
    older = Older()
    sources = {"eodhd": Recent(), "bankier": older}
    assert refresh_benchmarks(engine, sources, NOW) == ("wig",)
    assert min(load_benchmarks(engine)["wig"].closes) == BOUGHT - timedelta(days=14)
    refresh_benchmarks(engine, sources, NOW + timedelta(days=1))
    assert older.calls == 1


@pytest.mark.parametrize("older", [Older(level=150), Older(error=True)])
def test_history_that_disagrees_or_fails_is_not_stored(engine: Engine, older: Older) -> None:
    sources = {"eodhd": Recent(), "bankier": older}
    refresh_benchmarks(engine, sources, NOW)
    assert min(load_benchmarks(engine)["wig"].closes) == TODAY - timedelta(days=30)
    refresh_benchmarks(engine, sources, NOW + timedelta(hours=1))
    assert older.calls == 1  # not again the same day


def test_without_recent_levels_there_is_nothing_to_check_history_against(engine: Engine) -> None:
    older = Older()
    assert refresh_benchmarks(engine, {"bankier": older}, NOW) == ()
    assert older.calls == 0


def millis(day: date) -> int:
    return int(datetime(day.year, day.month, day.day, tzinfo=UTC).timestamp()) * 1000


class TestBankier:
    @respx.mock
    def test_long_ranges_are_asked_in_windows(self) -> None:
        first, later = date(2021, 1, 4), date(2024, 1, 2)
        route = respx.get(URL).respond(
            json={"main": [[millis(first), 100.5], [millis(later), 200]]}
        )
        with httpx.Client() as http:
            series = BankierClient(http).daily_closes("WIG", date(2021, 1, 1), date(2025, 1, 1))
        assert route.call_count == 2
        assert [(c.day, c.close) for c in series.closes] == [(first, D("100.5")), (later, D(200))]

    @pytest.mark.parametrize(
        "answer",
        [httpx.Response(500), httpx.Response(200, json={}), httpx.ConnectError("no network")],
    )
    @respx.mock
    def test_bad_answers_are_provider_errors(self, answer: httpx.Response | Exception) -> None:
        if isinstance(answer, Exception):
            respx.get(URL).mock(side_effect=answer)
        else:
            respx.get(URL).mock(return_value=answer)
        with httpx.Client() as http, pytest.raises(ProviderError):
            BankierClient(http).daily_closes("WIG", date(2025, 1, 1), date(2025, 2, 1))
