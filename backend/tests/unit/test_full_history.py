"""Full price history from Yahoo: turned back into quoted prices, checked against the owner's
trades, and only filling days that have no price yet."""

from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
import respx
from sqlalchemy import Engine, select

from myportfolio.db.market import store_close, store_closes
from myportfolio.db.models import PricePointRow
from myportfolio.db.session import session_scope
from myportfolio.domain.money import Currency
from myportfolio.providers.base import (
    DailyClose,
    NotFoundError,
    PriceSeries,
    ProviderError,
    QuotaExceededError,
)
from myportfolio.providers.yahoo import BASE_URL, YahooClient, yahoo_symbol
from myportfolio.services.full_history import fill_history
from tests.market_support import TODAY, buy, instrument, new_database, sell

D = Decimal
BOUGHT, SOLD = date(2024, 3, 4), date(2024, 5, 6)


def stamp(day: date) -> int:
    return int(datetime(day.year, day.month, day.day, 12, tzinfo=UTC).timestamp())


class TestSymbols:
    @pytest.mark.parametrize(
        ("provider", "theirs", "expected"),
        [
            ("eodhd", "ZZZ.WAR", "ZZZ.WA"),
            ("eodhd", "ZZZ.XETRA", "ZZZ.DE"),
            ("eodhd", "ZZZ.LSE", "ZZZ.L"),
            ("eodhd", "ZZZ.AS", "ZZZ.AS"),
            ("twelvedata", "ZZZ.B", "ZZZ-B"),
            ("eodhd", "ZZZ", None),
            ("manual", "", None),
        ],
    )
    def test_each_market_has_its_yahoo_name(
        self, provider: str, theirs: str, expected: str | None
    ) -> None:
        assert yahoo_symbol(provider, theirs) == expected


class TestClient:
    @respx.mock
    def test_closes_before_a_split_are_the_prices_quoted_then(self) -> None:
        days = [date(2024, 3, 4), date(2024, 3, 5), date(2024, 3, 6)]
        respx.get(f"{BASE_URL}/ZZZ").respond(
            json={
                "chart": {
                    "result": [
                        {
                            "meta": {"currency": "USD", "gmtoffset": 0},
                            "timestamp": [stamp(d) for d in days],
                            "indicators": {"quote": [{"close": [25.000000001, None, 26]}]},
                            "events": {
                                "splits": {
                                    "x": {"date": stamp(days[2]), "numerator": 4, "denominator": 1}
                                }
                            },
                        }
                    ]
                }
            }
        )
        with httpx.Client() as http:
            series = YahooClient(http).daily_closes("ZZZ", days[0], days[2])
        assert series.currency == "USD"
        assert series.closes == (DailyClose(days[0], D(100)), DailyClose(days[2], D(26)))

    @pytest.mark.parametrize(
        ("status", "error"),
        [(404, NotFoundError), (429, QuotaExceededError), (500, ProviderError)],
    )
    @respx.mock
    def test_failures_are_provider_errors(self, status: int, error: type[Exception]) -> None:
        respx.get(f"{BASE_URL}/ZZZ").respond(status)
        with httpx.Client() as http, pytest.raises(error):
            YahooClient(http).daily_closes("ZZZ", BOUGHT, SOLD)

    @respx.mock
    def test_a_strange_answer_or_no_network_is_a_provider_error(self) -> None:
        respx.get(f"{BASE_URL}/ZZZ").respond(json={"chart": {"result": []}})
        respx.get(f"{BASE_URL}/YYY").mock(side_effect=httpx.ConnectError("down"))
        with httpx.Client() as http:
            for symbol in ("ZZZ", "YYY"):
                with pytest.raises(ProviderError):
                    YahooClient(http).daily_closes(symbol, BOUGHT, SOLD)


class Source:
    def __init__(
        self, price: str = "105", currency: str = "USD", error: Exception | None = None
    ) -> None:
        self.price, self.currency, self.error = D(price), currency, error
        self.calls: list[str] = []

    def daily_closes(self, symbol: str, start: date, end: date) -> PriceSeries:
        self.calls.append(symbol)
        if self.error:
            raise self.error
        days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
        return PriceSeries(
            symbol, tuple(DailyClose(d, self.price) for d in days), currency=self.currency
        )


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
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


class TestFill:
    def test_sold_and_held_instruments_get_their_whole_history(self, engine: Engine) -> None:
        report = fill_history(engine, Source(), TODAY)
        assert report.stored == ("GONE.US", "KEPT.US")
        assert min(stored(engine, "GONE.US")) == BOUGHT - timedelta(days=7)
        assert max(stored(engine, "GONE.US")) == SOLD
        assert max(stored(engine, "KEPT.US")) == TODAY - timedelta(days=1)

    def test_a_stored_price_is_not_overwritten_and_nothing_is_fetched_twice(
        self, engine: Engine
    ) -> None:
        with session_scope(engine) as session:
            store_close(session, "KEPT.US", "twelvedata", BOUGHT, D(99))
        source = Source()
        fill_history(engine, source, TODAY)
        assert stored(engine, "KEPT.US")[BOUGHT] == D(99)
        assert fill_history(engine, source, TODAY).stored == ()
        assert len(source.calls) == 2

    @pytest.mark.parametrize("source", [Source(price="900"), Source(currency="GBp")])
    def test_a_series_that_does_not_match_the_trades_is_rejected(
        self, engine: Engine, source: Source
    ) -> None:
        report = fill_history(engine, source, TODAY)
        assert report.unavailable == ("GONE.US", "KEPT.US")
        assert stored(engine, "GONE.US") == {}

    def test_an_unknown_symbol_keeps_the_estimate(self, engine: Engine) -> None:
        report = fill_history(engine, Source(error=NotFoundError("no")), TODAY)
        assert report.unavailable == ("GONE.US", "KEPT.US")

    def test_an_outage_is_retried_another_day(self, engine: Engine) -> None:
        down = Source(error=ProviderError("down"))
        fill_history(engine, down, TODAY)
        fill_history(engine, down, TODAY)
        assert len(down.calls) == 2
        assert fill_history(engine, Source(), TODAY + timedelta(days=1)).stored

    def test_a_rate_limit_stops_the_run(self, engine: Engine) -> None:
        limited = Source(error=QuotaExceededError("slow down"))
        fill_history(engine, limited, TODAY)
        assert len(limited.calls) == 1


def test_a_daily_refresh_keeps_history_older_than_what_it_fetched(engine: Engine) -> None:
    with session_scope(engine) as session:
        store_close(session, "KEPT.US", "yahoo", BOUGHT, D(80))
    with session_scope(engine) as session:
        store_closes(session, "KEPT.US", "twelvedata", {TODAY: D(120)})
    assert stored(engine, "KEPT.US") == {BOUGHT: D(80), TODAY: D(120)}


def test_pence_closes_agree_with_trades_booked_in_pounds(tmp_path: Path) -> None:
    listed = instrument("PPP.UK", "GBP", "eodhd").model_copy(
        update={"price_unit": "minor", "provider_symbol": "PPP.LSE"}
    )
    trade = buy("PPP.UK", BOUGHT, price="1.00", currency=Currency.GBP)
    engine = new_database(tmp_path, [listed], [trade])
    report = fill_history(engine, Source("101", currency="GBp"), TODAY)
    assert report.stored == ("PPP.UK",)
