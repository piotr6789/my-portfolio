"""Real closes for instruments that were sold: fetched once, without starving today's prices."""

from collections.abc import Iterator
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
import respx
from sqlalchemy import Engine, select

from myportfolio.db.bootstrap import load_real_ledger
from myportfolio.db.models import PricePointRow
from myportfolio.db.session import session_scope
from myportfolio.providers.base import (
    DailyBudget,
    DailyClose,
    NotFoundError,
    PriceSeries,
    ProviderError,
    QuotaExceededError,
)
from myportfolio.providers.eodhd import EodhdClient
from myportfolio.providers.twelvedata import TwelveDataClient
from myportfolio.services.history_backfill import backfill_history
from myportfolio.services.real_context import real_context
from tests.market_support import TODAY, buy, instrument, new_database, sell

D = Decimal
BOUGHT, SOLD = date(2026, 3, 2), date(2026, 5, 4)


class History:
    def __init__(self, error: Exception | None = None, calls_left: int | None = None) -> None:
        self.error = error
        self.calls: list[tuple[str, date, date]] = []
        self.calls_left = calls_left

    def daily_closes(self, symbol: str, start: date, end: date) -> PriceSeries:
        self.calls.append((symbol, start, end))
        if self.calls_left is not None:
            self.calls_left -= 1
        if self.error:
            raise self.error
        days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
        return PriceSeries(symbol, tuple(DailyClose(d, D(50)) for d in days if d.weekday() < 5))


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    """One instrument sold, one still held (with today's price)."""
    engine = new_database(
        tmp_path,
        instruments=[instrument("GONE.US"), instrument("KEPT.US")],
        entries=[buy("GONE.US", BOUGHT), sell("GONE.US", SOLD), buy("KEPT.US", BOUGHT)],
    )
    yield engine
    engine.dispose()


def stored(engine: Engine, symbol: str) -> dict[date, Decimal]:
    with session_scope(engine) as session:
        rows = session.scalars(select(PricePointRow).where(PricePointRow.symbol == symbol))
        return {r.day: r.close for r in rows}


class TestBackfill:
    def test_a_sold_instrument_gets_closes_for_the_time_it_was_held(self, engine: Engine) -> None:
        source = History()
        report = backfill_history(engine, {"twelvedata": source}, TODAY)
        assert report.stored == ("GONE.US",)
        assert source.calls == [("GONE", BOUGHT - timedelta(days=7), SOLD)]
        assert stored(engine, "GONE.US")[SOLD] == D(50)
        assert stored(engine, "KEPT.US") == {}  # held instruments are the daily refresh's job

    def test_it_is_fetched_only_once(self, engine: Engine) -> None:
        source = History()
        backfill_history(engine, {"twelvedata": source}, TODAY)
        assert backfill_history(engine, {"twelvedata": source}, TODAY).stored == ()
        assert len(source.calls) == 1

    def test_an_instrument_the_provider_does_not_know_is_not_asked_again(
        self, engine: Engine
    ) -> None:
        source = History(NotFoundError("no"))
        assert backfill_history(engine, {"twelvedata": source}, TODAY).unavailable == ("GONE.US",)
        backfill_history(engine, {"twelvedata": source}, TODAY + timedelta(days=1))
        assert len(source.calls) == 1

    def test_a_passing_failure_is_retried_the_next_day_not_before(self, engine: Engine) -> None:
        source = History(ProviderError("offline"))
        backfill_history(engine, {"twelvedata": source}, TODAY)
        backfill_history(engine, {"twelvedata": source}, TODAY)
        assert len(source.calls) == 1
        backfill_history(engine, {"twelvedata": source}, TODAY + timedelta(days=1))
        assert len(source.calls) == 2

    def test_a_spent_quota_leaves_the_work_for_later(self, engine: Engine) -> None:
        backfill_history(engine, {"twelvedata": History(QuotaExceededError("limit"))}, TODAY)
        assert backfill_history(engine, {"twelvedata": History()}, TODAY).stored == ("GONE.US",)

    def test_calls_reserved_for_todays_prices_are_not_used(self, engine: Engine) -> None:
        source = History(calls_left=5)
        assert backfill_history(engine, {"twelvedata": source}, TODAY, reserve=5).stored == ()
        assert source.calls == []
        assert backfill_history(engine, {"twelvedata": source}, TODAY, reserve=4).stored

    def test_what_was_sold_before_the_longest_chart_is_not_fetched(self, engine: Engine) -> None:
        source = History()
        backfill_history(engine, {"twelvedata": source}, SOLD + timedelta(days=400))
        assert source.calls == []

    def test_without_a_key_nothing_is_marked_as_done(self, engine: Engine) -> None:
        assert backfill_history(engine, {}, TODAY).stored == ()
        assert backfill_history(engine, {"twelvedata": History()}, TODAY).stored == ("GONE.US",)

    def test_the_app_still_loads_when_a_sold_instrument_has_no_price_today(
        self, engine: Engine
    ) -> None:
        with session_scope(engine) as session:
            session.add(PricePointRow(symbol="KEPT.US", day=TODAY, close=D(60), source="t"))
        backfill_history(engine, {"twelvedata": History()}, TODAY)
        ledger = load_real_ledger(engine)
        assert ledger is not None
        assert real_context(ledger).prices.price("GONE.US", SOLD) == D(50)


class TestApproximateHistory:
    def test_instruments_without_closes_are_named_until_they_are_fetched(
        self, engine: Engine
    ) -> None:
        with session_scope(engine) as session:
            for day in (BOUGHT, TODAY):
                session.add(PricePointRow(symbol="KEPT.US", day=day, close=D(60), source="t"))
        before = load_real_ledger(engine)
        assert before is not None
        assert real_context(before).approximate_history == ("GONE.US",)
        backfill_history(engine, {"twelvedata": History()}, TODAY)
        after = load_real_ledger(engine)
        assert after is not None
        assert real_context(after).approximate_history == ()


class TestProviders:
    @respx.mock
    def test_twelve_data_history_is_not_split_adjusted(self) -> None:
        # the ledger holds the quantities of the day, so the price of the day is what fits them
        route = respx.get("https://api.twelvedata.com/time_series").respond(json={"values": []})
        with httpx.Client() as http:
            TwelveDataClient("k", http).daily_closes("ZZZ", BOUGHT, SOLD)
        assert route.calls.last.request.url.params["adjust"] == "none"

    def test_eodhd_reports_how_many_calls_are_left_today(self, tmp_path: Path) -> None:
        with httpx.Client() as http:
            assert EodhdClient("t", http, DailyBudget(tmp_path / "b.json", 19)).calls_left == 19
            assert EodhdClient("t", http).calls_left is None
