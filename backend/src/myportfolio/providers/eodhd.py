"""EODHD client (daily closes). Free plan: 20 calls per day, and failed calls are billed too.

EODHD only accepts the token as a query parameter, so URLs must never be logged or put into
error messages (``configure_logging`` silences the httpx request log for the same reason).
"""

from datetime import date
from decimal import Decimal

import httpx

from myportfolio.providers.base import (
    CallBudget,
    DailyBudget,
    DailyClose,
    NotFoundError,
    PriceSeries,
    ProviderError,
    QuotaExceededError,
    parse_day,
    parse_json,
)

BASE_URL = "https://eodhd.com/api"
FREE_PLAN_DAILY_CALLS = 20


class EodhdClient:
    def __init__(
        self, api_token: str, http: httpx.Client, budget: CallBudget | DailyBudget | None = None
    ) -> None:
        self._token = api_token
        self._http = http
        self._budget = budget

    @property
    def calls_left(self) -> int | None:
        """Calls left in the budget, or ``None`` when there is no budget."""
        return self._budget.remaining if self._budget else None

    def latest_price(self, symbol: str) -> Decimal:
        """The latest price (delayed by 15-20 minutes on most exchanges). Costs one call."""
        if self._budget:
            self._budget.spend()
        try:
            response = self._http.get(
                f"{BASE_URL}/real-time/{symbol}",
                params={"api_token": self._token, "fmt": "json"},
            )
        except httpx.HTTPError as error:
            raise ProviderError(f"EODHD request failed ({type(error).__name__})") from None
        status = response.status_code
        if status == 404:
            raise NotFoundError(f"EODHD has no ticker {symbol}")
        if status in (402, 429):
            raise QuotaExceededError("EODHD daily or rate limit reached")
        if status != 200:
            raise ProviderError(f"EODHD returned HTTP {status} for {symbol}")
        body = parse_json(response.text)
        try:
            price = Decimal(str(body["close"]))
        except (KeyError, TypeError, ArithmeticError) as error:
            raise ProviderError(f"EODHD returned no price for {symbol}") from error
        if not price.is_finite() or price <= 0:
            raise ProviderError(f"EODHD returned no price for {symbol}")
        return price

    def daily_closes(self, symbol: str, start: date, end: date) -> PriceSeries:
        """``symbol`` is ``TICKER.EXCHANGE``, e.g. ``ABC.WAR`` (Warsaw), ``.AS``, ``.LSE``."""
        if self._budget:
            self._budget.spend()
        params = {
            "api_token": self._token,
            "fmt": "json",
            "from": start.isoformat(),
            "to": end.isoformat(),
            "period": "d",
            "order": "a",
        }
        try:
            response = self._http.get(f"{BASE_URL}/eod/{symbol}", params=params)
        except httpx.HTTPError as error:
            raise ProviderError(f"EODHD request failed ({type(error).__name__})") from None

        status = response.status_code
        if status == 404:
            raise NotFoundError(f"EODHD has no ticker {symbol}")
        if status in (402, 429):
            raise QuotaExceededError("EODHD daily or rate limit reached")
        if status in (401, 403):
            raise ProviderError("EODHD rejected the API token or the plan does not cover this data")
        if status != 200:
            raise ProviderError(f"EODHD returned HTTP {status} for {symbol}")

        body = parse_json(response.text)
        if not isinstance(body, list):
            raise ProviderError("EODHD returned an unexpected payload")
        try:
            closes = tuple(
                DailyClose(parse_day(row["date"]), Decimal(str(row["close"]))) for row in body
            )
        except (KeyError, TypeError, ArithmeticError) as error:
            raise ProviderError("EODHD returned an unexpected payload") from error
        return PriceSeries(symbol, closes)
