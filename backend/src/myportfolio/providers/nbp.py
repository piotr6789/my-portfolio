"""NBP Web API client: official average exchange rates (table A), free, no key.

Rates are PLN per 1 unit of the foreign currency. Weekends and holidays have no rate, so
callers pick the last published rate before a date (see docs/03-calculations.md).
"""

from datetime import date
from decimal import Decimal

import httpx

from myportfolio.providers.base import (
    NotFoundError,
    ProviderError,
    parse_day,
    parse_json,
)

BASE_URL = "https://api.nbp.pl/api/exchangerates/rates/a"
MAX_RANGE_DAYS = 93  # documented API limit for one range request


class NbpClient:
    def __init__(self, http: httpx.Client) -> None:
        self._http = http

    def rates(self, currency: str, start: date, end: date) -> dict[date, Decimal]:
        if (end - start).days > MAX_RANGE_DAYS:
            raise ValueError(f"NBP allows at most {MAX_RANGE_DAYS} days per request")
        code = currency.lower()
        try:
            response = self._http.get(
                f"{BASE_URL}/{code}/{start.isoformat()}/{end.isoformat()}/",
                params={"format": "json"},
            )
        except httpx.HTTPError as error:
            raise ProviderError(f"NBP request failed ({type(error).__name__})") from None
        if response.status_code == 404:
            raise NotFoundError(f"NBP has no {currency} rates between {start} and {end}")
        if response.status_code != 200:
            raise ProviderError(f"NBP returned HTTP {response.status_code}")
        body = parse_json(response.text)
        try:
            return {
                parse_day(row["effectiveDate"]): Decimal(str(row["mid"])) for row in body["rates"]
            }
        except (KeyError, TypeError, ArithmeticError) as error:
            raise ProviderError("NBP returned an unexpected payload") from error
