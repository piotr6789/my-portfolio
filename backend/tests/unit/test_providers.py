import logging
from datetime import date
from decimal import Decimal

import httpx
import pytest
import respx

from myportfolio.observability.logging import configure_logging
from myportfolio.providers.base import (
    CallBudget,
    DailyClose,
    NotFoundError,
    PriceSeries,
    ProviderError,
    QuotaExceededError,
    RateLimiter,
    parse_day,
    parse_json,
)
from myportfolio.providers.eodhd import EodhdClient
from myportfolio.providers.nbp import NbpClient
from myportfolio.providers.twelvedata import TwelveDataClient

SECRET = "sup3r-s3cret-key-value"
START, END = date(2026, 11, 25), date(2026, 11, 30)


@pytest.fixture
def http() -> httpx.Client:
    with httpx.Client() as client:
        yield client  # type: ignore[misc]


class TestBase:
    def test_json_decimals_are_exact(self) -> None:
        assert parse_json('{"a": 121.56}')["a"] == Decimal("121.56")
        assert isinstance(parse_json("[0.1]")[0], Decimal)

    def test_invalid_json_is_a_provider_error(self) -> None:
        with pytest.raises(ProviderError, match="invalid JSON"):
            parse_json("<html>")

    def test_parse_day_accepts_dates_and_datetimes(self) -> None:
        assert parse_day("2026-11-27") == date(2026, 11, 27)
        assert parse_day("2026-11-27 16:00:00") == date(2026, 11, 27)
        with pytest.raises(ProviderError):
            parse_day("27.11.2026")

    def test_series_helpers(self) -> None:
        series = PriceSeries(
            "X",
            (DailyClose(date(2026, 1, 1), Decimal(1)), DailyClose(date(2026, 1, 2), Decimal(2))),
        )
        assert series.on(date(2026, 1, 2)) == Decimal(2)
        assert series.on(date(2026, 1, 3)) is None
        assert series.last() == DailyClose(date(2026, 1, 2), Decimal(2))
        assert PriceSeries("Y", ()).last() is None

    def test_budget_refuses_to_go_over_the_limit(self) -> None:
        budget = CallBudget(2)
        budget.spend()
        budget.spend()
        assert budget.remaining == 0
        with pytest.raises(QuotaExceededError, match="budget"):
            budget.spend()

    def test_rate_limiter_spaces_calls(self) -> None:
        now = [100.0]
        sleeps: list[float] = []

        def sleep(seconds: float) -> None:
            sleeps.append(seconds)
            now[0] += seconds

        limiter = RateLimiter(8.0, clock=lambda: now[0], sleep=sleep)
        limiter.wait()  # first call: no wait
        now[0] += 3.0
        limiter.wait()  # 3s elapsed: wait the remaining 5s
        limiter.wait()  # immediately again: wait a full interval
        assert sleeps == [pytest.approx(5.0), pytest.approx(8.0)]


class TestTwelveData:
    @respx.mock
    def test_parses_closes_and_metadata_and_sends_the_key_in_a_header(
        self, http: httpx.Client
    ) -> None:
        route = respx.get("https://api.twelvedata.com/time_series").respond(
            json={
                "meta": {"symbol": "AAPL", "currency": "USD", "exchange": "NASDAQ"},
                "values": [
                    {"datetime": "2026-11-26", "close": "355.10"},
                    {"datetime": "2026-11-27", "close": "358.54001"},
                ],
                "status": "ok",
            }
        )
        series = TwelveDataClient(SECRET, http).daily_closes("AAPL", START, END)
        assert series.currency == "USD"
        assert series.exchange == "NASDAQ"
        assert series.on(date(2026, 11, 27)) == Decimal("358.54001")
        request = route.calls.last.request
        assert request.headers["Authorization"] == f"apikey {SECRET}"
        assert SECRET not in str(request.url)
        assert request.url.params["interval"] == "1day"

    @respx.mock
    def test_exchange_is_forwarded(self, http: httpx.Client) -> None:
        route = respx.get("https://api.twelvedata.com/time_series").respond(
            json={"meta": {}, "values": [], "status": "ok"}
        )
        TwelveDataClient(SECRET, http).daily_closes("X", START, END, exchange="NYSE")
        assert route.calls.last.request.url.params["exchange"] == "NYSE"

    @respx.mock
    def test_not_found_is_reported_even_with_http_200(self, http: httpx.Client) -> None:
        respx.get("https://api.twelvedata.com/time_series").respond(
            json={"code": 404, "message": "symbol not found", "status": "error"}
        )
        with pytest.raises(NotFoundError, match="ABCD"):
            TwelveDataClient(SECRET, http).daily_closes("ABCD", START, END)

    @respx.mock
    def test_rate_limit_is_a_quota_error(self, http: httpx.Client) -> None:
        respx.get("https://api.twelvedata.com/time_series").respond(
            429, json={"code": 429, "message": "limit", "status": "error"}
        )
        with pytest.raises(QuotaExceededError):
            TwelveDataClient(SECRET, http).daily_closes("AAPL", START, END)

    @respx.mock
    def test_other_errors_and_bad_payloads(self, http: httpx.Client) -> None:
        respx.get("https://api.twelvedata.com/time_series").respond(
            json={"code": 400, "message": "bad", "status": "error"}
        )
        with pytest.raises(ProviderError, match="code 400"):
            TwelveDataClient(SECRET, http).daily_closes("AAPL", START, END)
        respx.get("https://api.twelvedata.com/time_series").respond(
            json={"meta": {}, "values": [{"nope": 1}], "status": "ok"}
        )
        with pytest.raises(ProviderError, match="unexpected payload"):
            TwelveDataClient(SECRET, http).daily_closes("AAPL", START, END)

    @respx.mock
    def test_network_errors_never_leak_the_url(self, http: httpx.Client) -> None:
        respx.get("https://api.twelvedata.com/time_series").mock(
            side_effect=httpx.ConnectError("boom")
        )
        with pytest.raises(ProviderError) as error:
            TwelveDataClient(SECRET, http).daily_closes("AAPL", START, END)
        assert SECRET not in str(error.value)
        assert "twelvedata.com" not in str(error.value)

    @respx.mock
    def test_limiter_is_used_before_each_call(self, http: httpx.Client) -> None:
        respx.get("https://api.twelvedata.com/time_series").respond(
            json={"meta": {}, "values": [], "status": "ok"}
        )
        waits: list[int] = []
        limiter = RateLimiter(0.0, sleep=lambda s: None)
        limiter.wait = lambda: waits.append(1)  # type: ignore[method-assign]
        TwelveDataClient(SECRET, http, limiter).daily_closes("AAPL", START, END)
        assert waits == [1]


class TestEodhd:
    @respx.mock
    def test_parses_exact_decimals_and_sends_the_expected_query(self, http: httpx.Client) -> None:
        route = respx.get("https://eodhd.com/api/eod/ABC.WAR").respond(
            text='[{"date":"2026-11-27","close":121.56},{"date":"2026-11-30","close":120.1}]'
        )
        series = EodhdClient(SECRET, http).daily_closes("ABC.WAR", START, END)
        assert [c.close for c in series.closes] == [Decimal("121.56"), Decimal("120.1")]
        params = route.calls.last.request.url.params
        assert params["fmt"] == "json"
        assert params["from"] == "2026-11-25"
        assert params["to"] == "2026-11-30"

    @respx.mock
    def test_every_call_spends_budget_even_when_it_fails(self, http: httpx.Client) -> None:
        respx.get("https://eodhd.com/api/eod/NOPE.WAR").respond(404, text="Ticker Not Found")
        budget = CallBudget(1)
        client = EodhdClient(SECRET, http, budget)
        with pytest.raises(NotFoundError):
            client.daily_closes("NOPE.WAR", START, END)
        assert budget.remaining == 0
        with pytest.raises(QuotaExceededError, match="budget"):
            client.daily_closes("NOPE.WAR", START, END)

    @pytest.mark.parametrize(
        ("status", "error"),
        [
            (402, QuotaExceededError),
            (429, QuotaExceededError),
            (401, ProviderError),
            (403, ProviderError),
            (500, ProviderError),
        ],
    )
    @respx.mock
    def test_status_codes_map_to_errors(
        self, http: httpx.Client, status: int, error: type[Exception]
    ) -> None:
        respx.get("https://eodhd.com/api/eod/X.WAR").respond(status)
        with pytest.raises(error):
            EodhdClient(SECRET, http).daily_closes("X.WAR", START, END)

    @respx.mock
    def test_payload_problems(self, http: httpx.Client) -> None:
        respx.get("https://eodhd.com/api/eod/X.WAR").respond(json={"not": "a list"})
        with pytest.raises(ProviderError, match="unexpected payload"):
            EodhdClient(SECRET, http).daily_closes("X.WAR", START, END)
        respx.get("https://eodhd.com/api/eod/Y.WAR").respond(json=[{"date": "2026-11-27"}])
        with pytest.raises(ProviderError, match="unexpected payload"):
            EodhdClient(SECRET, http).daily_closes("Y.WAR", START, END)

    @respx.mock
    def test_errors_never_contain_the_token_or_url(self, http: httpx.Client) -> None:
        respx.get("https://eodhd.com/api/eod/X.WAR").mock(side_effect=httpx.ReadTimeout("slow"))
        with pytest.raises(ProviderError) as error:
            EodhdClient(SECRET, http).daily_closes("X.WAR", START, END)
        assert SECRET not in str(error.value)
        assert "eodhd.com" not in str(error.value)


class TestNbp:
    @respx.mock
    def test_parses_rates_as_exact_decimals(self, http: httpx.Client) -> None:
        respx.get(url__regex=r"https://api\.nbp\.pl/api/exchangerates/rates/a/usd/.*").respond(
            text='{"rates":[{"no":"1","effectiveDate":"2026-11-27","mid":3.6521}]}'
        )
        rates = NbpClient(http).rates("USD", START, END)
        assert rates == {date(2026, 11, 27): Decimal("3.6521")}

    @respx.mock
    def test_no_data_is_not_found(self, http: httpx.Client) -> None:
        respx.get(url__regex=r"https://api\.nbp\.pl/.*").respond(404, text="404 NotFound")
        with pytest.raises(NotFoundError, match="USD"):
            NbpClient(http).rates("USD", START, END)

    @respx.mock
    def test_server_errors_and_payloads(self, http: httpx.Client) -> None:
        respx.get(url__regex=r"https://api\.nbp\.pl/.*").respond(500)
        with pytest.raises(ProviderError, match="HTTP 500"):
            NbpClient(http).rates("EUR", START, END)
        respx.get(url__regex=r"https://api\.nbp\.pl/.*").respond(json={"oops": 1})
        with pytest.raises(ProviderError, match="unexpected payload"):
            NbpClient(http).rates("EUR", START, END)

    def test_range_longer_than_the_api_limit_is_rejected(self, http: httpx.Client) -> None:
        with pytest.raises(ValueError, match="93"):
            NbpClient(http).rates("USD", date(2026, 1, 1), date(2026, 6, 1))

    @respx.mock
    def test_network_failure_is_a_provider_error(self, http: httpx.Client) -> None:
        respx.get(url__regex=r"https://api\.nbp\.pl/.*").mock(side_effect=httpx.ConnectError("x"))
        with pytest.raises(ProviderError, match="ConnectError"):
            NbpClient(http).rates("USD", START, END)


def test_httpx_request_logging_is_silenced_so_urls_with_keys_never_reach_logs() -> None:
    configure_logging("DEBUG", json_logs=True)
    assert logging.getLogger("httpx").level == logging.WARNING
    assert logging.getLogger("httpcore").level == logging.WARNING
