"""Yahoo Finance daily closes: the opt-in source of full price history (ADR-0010).

Unofficial API without a key. Its closes are adjusted for later splits, while the ledger holds the
quantities of the day, so they are turned back into the prices actually quoted then."""

from datetime import UTC, date, datetime, time
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

from myportfolio.providers.base import (
    DailyClose,
    NotFoundError,
    PriceSeries,
    ProviderError,
    QuotaExceededError,
    RateLimiter,
    parse_json,
)
from myportfolio.providers.symbols import PROVIDER_EODHD, PROVIDER_TWELVE_DATA

BASE_URL = "https://query1.finance.yahoo.com/v8/finance/chart"
INTERVAL_SECONDS = 1.5
NO_END = 9_999_999_999  # up to now: later splits are needed even for an old window
PRECISION = Decimal("0.0001")  # the feed carries binary floating point noise
# EODHD exchange code -> Yahoo suffix
_SUFFIXES = {"WAR": "WA", "XETRA": "DE", "AS": "AS", "LSE": "L"}


def yahoo_symbol(provider: str, provider_symbol: str) -> str | None:
    """Yahoo's name for an instrument known to one of the other providers."""
    if provider == PROVIDER_TWELVE_DATA and provider_symbol:
        return provider_symbol.replace(".", "-")
    if provider == PROVIDER_EODHD:
        base, _, code = provider_symbol.rpartition(".")
        if base and code in _SUFFIXES:
            return f"{base}.{_SUFFIXES[code]}"
    return None


class YahooClient:
    def __init__(self, http: httpx.Client, limiter: RateLimiter | None = None) -> None:
        self._http = http
        self._limiter = limiter

    def daily_closes(self, symbol: str, start: date, end: date) -> PriceSeries:
        if self._limiter:
            self._limiter.wait()
        try:
            response = self._http.get(
                f"{BASE_URL}/{symbol}",
                params={
                    "period1": int(datetime.combine(start, time(), UTC).timestamp()),
                    "period2": NO_END,
                    "interval": "1d",
                    "events": "split",
                },
                headers={"User-Agent": "Mozilla/5.0"},
            )
        except httpx.HTTPError as error:
            raise ProviderError(f"Yahoo request failed ({type(error).__name__})") from None
        if response.status_code == 429:
            raise QuotaExceededError("Yahoo rate limit reached")
        if response.status_code == 404:
            raise NotFoundError(f"Yahoo has no data for {symbol}")
        if response.status_code != 200:
            raise ProviderError(f"Yahoo error for {symbol} (code {response.status_code})")
        try:
            result = parse_json(response.text)["chart"]["result"][0]
            closes = _quoted_closes(result, end)
            currency = result["meta"]["currency"]
        except (KeyError, IndexError, TypeError, InvalidOperation, ZeroDivisionError) as error:
            raise ProviderError("Yahoo returned an unexpected payload") from error
        return PriceSeries(symbol, closes, currency=currency)


def _quoted_closes(result: dict[str, Any], end: date) -> tuple[DailyClose, ...]:
    offset = int(result["meta"].get("gmtoffset", 0))

    def day_of(stamp: int) -> date:
        return datetime.fromtimestamp(int(stamp) + offset, UTC).date()

    splits = [
        (day_of(s["date"]), Decimal(str(s["numerator"])) / Decimal(str(s["denominator"])))
        for s in result.get("events", {}).get("splits", {}).values()
    ]
    closes: dict[date, Decimal] = {}
    values = result["indicators"]["quote"][0].get("close", [])
    for stamp, value in zip(result.get("timestamp", []), values, strict=False):
        day = day_of(stamp)
        if value is None or day > end:
            continue
        price = Decimal(str(value))
        for split_day, ratio in splits:
            if split_day > day:
                price *= ratio
        closes[day] = price.quantize(PRECISION)
    return tuple(DailyClose(d, c) for d, c in sorted(closes.items()))
