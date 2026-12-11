"""Bankier.pl chart data: the older history of the WIG index (ADR-0010).

Unofficial endpoint without a key, behind the same switch as Yahoo. Its series stopped in January
2026 when checked, so it only fills the past that EODHD's free plan does not reach."""

from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation

import httpx

from myportfolio.providers.base import (
    DailyClose,
    PriceSeries,
    ProviderError,
    parse_json,
)

URL = "https://www.bankier.pl/new-charts/get-data"
WINDOW = timedelta(days=1000)  # one answer holds at most 1000 sessions


class BankierClient:
    def __init__(self, http: httpx.Client) -> None:
        self._http = http

    def daily_closes(self, symbol: str, start: date, end: date) -> PriceSeries:
        closes: dict[date, Decimal] = {}
        cursor = start
        while cursor <= end:
            stop = min(cursor + WINDOW, end)
            closes.update(self._window(symbol, cursor, stop))
            cursor = stop + timedelta(days=1)
        return PriceSeries(symbol, tuple(DailyClose(d, c) for d, c in sorted(closes.items())))

    def _window(self, symbol: str, start: date, end: date) -> dict[date, Decimal]:
        def millis(day: date) -> int:
            return int(datetime.combine(day, time(), UTC).timestamp()) * 1000

        try:
            response = self._http.get(
                URL,
                params={
                    "symbol": symbol,
                    "intraday": "false",
                    "type": "area",
                    "date_from": millis(start),
                    "date_to": millis(end),
                },
                headers={"User-Agent": "Mozilla/5.0"},
            )
        except httpx.HTTPError as error:
            raise ProviderError(f"Bankier request failed ({type(error).__name__})") from None
        if response.status_code != 200:
            raise ProviderError(f"Bankier returned HTTP {response.status_code}")
        try:
            points = {
                datetime.fromtimestamp(int(stamp) // 1000, UTC).date(): Decimal(str(value))
                for stamp, value in parse_json(response.text)["main"]
            }
        except (KeyError, TypeError, ValueError, InvalidOperation) as error:
            raise ProviderError("Bankier returned an unexpected payload") from error
        return {day: close for day, close in points.items() if start <= day <= end and close > 0}
