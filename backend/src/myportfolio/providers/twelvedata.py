"""Twelve Data client (daily closes). Free plan: US markets only, 8 requests/min.

The API key is sent in the ``Authorization`` header, never in the URL.
"""

from datetime import date
from decimal import Decimal, InvalidOperation

import httpx

from myportfolio.providers.base import (
    DailyClose,
    NotFoundError,
    PriceSeries,
    ProviderError,
    QuotaExceededError,
    RateLimiter,
    parse_day,
    parse_json,
)

BASE_URL = "https://api.twelvedata.com"
FREE_PLAN_INTERVAL_SECONDS = 8.0  # 8 requests per minute, with a little safety margin


class TwelveDataClient:
    def __init__(
        self,
        api_key: str,
        http: httpx.Client,
        limiter: RateLimiter | None = None,
    ) -> None:
        self._key = api_key
        self._http = http
        self._limiter = limiter

    def latest_price(self, symbol: str) -> Decimal:
        """The latest traded price (real time for US listings on the free plan)."""
        if self._limiter:
            self._limiter.wait()
        try:
            response = self._http.get(
                f"{BASE_URL}/price",
                params={"symbol": symbol},
                headers={"Authorization": f"apikey {self._key}"},
            )
        except httpx.HTTPError as error:
            raise ProviderError(f"Twelve Data request failed ({type(error).__name__})") from None
        body = parse_json(response.text)
        code = body.get("code") if isinstance(body, dict) else None
        if response.status_code == 429 or code == 429:
            raise QuotaExceededError("Twelve Data rate or daily limit reached")
        if response.status_code == 404 or code == 404:
            raise NotFoundError(f"Twelve Data has no quote for {symbol} on this plan")
        try:
            price = Decimal(str(body["price"]))
        except (KeyError, TypeError, InvalidOperation) as error:
            raise ProviderError(f"Twelve Data returned no price for {symbol}") from error
        if not price.is_finite() or price <= 0:
            raise ProviderError(f"Twelve Data returned no price for {symbol}")
        return price

    def daily_closes(
        self, symbol: str, start: date, end: date, exchange: str | None = None
    ) -> PriceSeries:
        params = {
            "symbol": symbol,
            "interval": "1day",
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "order": "ASC",
            # raw closes: the default is split-adjusted, but the ledger holds the quantities of
            # the day and applies splits itself
            "adjust": "none",
        }
        if exchange:
            params["exchange"] = exchange
        if self._limiter:
            self._limiter.wait()
        try:
            response = self._http.get(
                f"{BASE_URL}/time_series",
                params=params,
                headers={"Authorization": f"apikey {self._key}"},
            )
        except httpx.HTTPError as error:
            raise ProviderError(f"Twelve Data request failed ({type(error).__name__})") from None
        body = parse_json(response.text)

        # Twelve Data reports most errors as JSON, sometimes with HTTP 200.
        code = body.get("code") if isinstance(body, dict) else None
        if response.status_code == 429 or code == 429:
            raise QuotaExceededError("Twelve Data rate or daily limit reached")
        if response.status_code == 404 or code == 404:
            raise NotFoundError(f"Twelve Data has no data for {symbol} on this plan")
        if response.status_code != 200 or (
            isinstance(body, dict) and body.get("status") == "error"
        ):
            raise ProviderError(
                f"Twelve Data error for {symbol} (code {code or response.status_code})"
            )

        try:
            closes = tuple(
                DailyClose(parse_day(row["datetime"]), Decimal(row["close"]))
                for row in body["values"]
            )
        except (KeyError, TypeError, InvalidOperation) as error:
            raise ProviderError("Twelve Data returned an unexpected payload") from error
        meta = body.get("meta", {})
        return PriceSeries(
            symbol, closes, currency=meta.get("currency"), exchange=meta.get("exchange")
        )
