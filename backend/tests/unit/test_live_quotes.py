from datetime import date
from decimal import Decimal

import httpx
import pytest
import respx

from myportfolio.demo.universe import InstrumentSpec
from myportfolio.providers.base import (
    DailyClose,
    NotFoundError,
    PriceSeries,
    ProviderError,
    QuotaExceededError,
)
from myportfolio.providers.eodhd import EodhdClient
from myportfolio.providers.twelvedata import TwelveDataClient
from myportfolio.services.market_refresh import _apply_latest

TODAY = date(2026, 12, 3)


@pytest.fixture
def http() -> httpx.Client:
    with httpx.Client() as client:
        yield client  # type: ignore[misc]


class TestTwelveData:
    @respx.mock
    def test_latest_price_is_an_exact_decimal(self, http: httpx.Client) -> None:
        route = respx.get("https://api.twelvedata.com/price").respond(json={"price": "81.86"})
        assert TwelveDataClient("k", http).latest_price("APH") == Decimal("81.86")
        assert "k" not in str(route.calls[0].request.url)  # the key is only in the header

    @respx.mock
    @pytest.mark.parametrize(
        ("response", "error"),
        [
            (httpx.Response(429, json={"code": 429}), QuotaExceededError),
            (httpx.Response(200, json={"code": 404, "status": "error"}), NotFoundError),
            (httpx.Response(200, json={"status": "error"}), ProviderError),
            (httpx.Response(200, json={"price": "0"}), ProviderError),
        ],
    )
    def test_failures_become_provider_errors(
        self, http: httpx.Client, response: httpx.Response, error: type[Exception]
    ) -> None:
        respx.get("https://api.twelvedata.com/price").mock(return_value=response)
        with pytest.raises(error):
            TwelveDataClient("k", http).latest_price("APH")

    @respx.mock
    def test_a_network_error_is_a_provider_error(self, http: httpx.Client) -> None:
        respx.get("https://api.twelvedata.com/price").mock(side_effect=httpx.ConnectError("x"))
        with pytest.raises(ProviderError, match="request failed"):
            TwelveDataClient("k", http).latest_price("APH")


class TestEodhd:
    @respx.mock
    def test_latest_price(self, http: httpx.Client) -> None:
        respx.get("https://eodhd.com/api/real-time/ZZZ.AS").respond(json={"close": 144.8})
        assert EodhdClient("t", http).latest_price("ZZZ.AS") == Decimal("144.8")

    @respx.mock
    @pytest.mark.parametrize(
        ("response", "error"),
        [
            (httpx.Response(404), NotFoundError),
            (httpx.Response(429), QuotaExceededError),
            (httpx.Response(500), ProviderError),
            (httpx.Response(200, json={"close": "NA"}), ProviderError),
            (httpx.Response(200, json={}), ProviderError),
        ],
    )
    def test_failures(
        self, http: httpx.Client, response: httpx.Response, error: type[Exception]
    ) -> None:
        respx.get("https://eodhd.com/api/real-time/X.AS").mock(return_value=response)
        with pytest.raises(error):
            EodhdClient("t", http).latest_price("X.AS")

    @respx.mock
    def test_a_network_error_is_a_provider_error(self, http: httpx.Client) -> None:
        respx.get("https://eodhd.com/api/real-time/X.AS").mock(side_effect=httpx.ConnectError("x"))
        with pytest.raises(ProviderError, match="request failed"):
            EodhdClient("t", http).latest_price("X.AS")


class Quoting:
    def __init__(self, prices: dict[str, Decimal | Exception]) -> None:
        self.prices = prices

    def latest_price(self, symbol: str) -> Decimal:
        value = self.prices[symbol]
        if isinstance(value, Exception):
            raise value
        return value


def spec(symbol: str, provider: str = "twelvedata") -> InstrumentSpec:
    return InstrumentSpec(
        symbol=symbol,
        name=symbol,
        kind="stock",
        country="US",
        currency="USD",
        price_unit="major",
        provider=provider,
        provider_symbol=symbol,
    )


def series(symbol: str) -> PriceSeries:
    return PriceSeries(symbol, (DailyClose(date(2026, 12, 2), Decimal(100)),))


class TestApplyLatest:
    def test_the_quote_becomes_todays_price(self) -> None:
        data = {"AAA": series("AAA")}
        live = _apply_latest(
            [spec("AAA")], {"twelvedata": Quoting({"AAA": Decimal("101.5")})}, data, TODAY
        )
        assert live == ("AAA",)
        assert [(c.day, c.close) for c in data["AAA"].closes] == [
            (date(2026, 12, 2), Decimal(100)),
            (TODAY, Decimal("101.5")),
        ]

    def test_a_failed_or_missing_quote_keeps_the_last_close(self) -> None:
        data = {"AAA": series("AAA"), "BBB": series("BBB")}
        sources = {"twelvedata": Quoting({"AAA": ProviderError("x"), "BBB": Decimal(5)})}
        live = _apply_latest([spec("AAA"), spec("BBB"), spec("CCC")], sources, data, TODAY)
        assert live == ("BBB",)
        assert data["AAA"].last() == DailyClose(date(2026, 12, 2), Decimal(100))

    def test_an_exhausted_quota_stops_that_provider(self) -> None:
        data = {"AAA": series("AAA"), "BBB": series("BBB")}
        quoting = Quoting({"AAA": QuotaExceededError("limit"), "BBB": Decimal(5)})
        assert _apply_latest([spec("AAA"), spec("BBB")], {"twelvedata": quoting}, data, TODAY) == ()

    def test_a_source_without_quotes_is_skipped(self) -> None:
        class Closes:
            def daily_closes(self, symbol: str, start: date, end: date) -> PriceSeries:
                raise AssertionError

        assert (
            _apply_latest([spec("AAA")], {"twelvedata": Closes()}, {"AAA": series("AAA")}, TODAY)
            == ()
        )
