"""Shared types for market-data providers.

Providers return exact ``Decimal`` prices parsed straight from the JSON text (never via float).
Error messages never contain URLs or credentials: some providers take the API key in the query
string, and URLs end up in logs and tracebacks.
"""

import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any


class ProviderError(Exception):
    """A provider call failed. The message is safe to log (no URL, no key)."""


class NotFoundError(ProviderError):
    """The symbol or the requested data does not exist (or is not covered by the plan)."""


class QuotaExceededError(ProviderError):
    """The provider's rate or daily limit is exhausted, or our own call budget is."""


@dataclass(frozen=True)
class DailyClose:
    day: date
    close: Decimal


@dataclass(frozen=True)
class PriceSeries:
    symbol: str
    closes: tuple[DailyClose, ...]  # ascending by date
    currency: str | None = None
    exchange: str | None = None

    def on(self, day: date) -> Decimal | None:
        return next((c.close for c in self.closes if c.day == day), None)

    def last(self) -> DailyClose | None:
        return self.closes[-1] if self.closes else None


@dataclass
class CallBudget:
    """Hard cap on billable calls, because failed calls are billed too on some free plans."""

    limit: int
    used: int = 0

    def spend(self) -> None:
        if self.used >= self.limit:
            raise QuotaExceededError(f"call budget of {self.limit} exhausted")
        self.used += 1

    @property
    def remaining(self) -> int:
        return self.limit - self.used


@dataclass
class DailyBudget:
    """A per-day call cap that survives restarts: the count is kept in a small JSON file and starts
    again at zero on a new day (the provider's own daily limit does not care about our restarts)."""

    path: Path
    limit: int
    today: Callable[[], date] = date.today

    def _used(self) -> int:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return int(data["used"]) if data["day"] == self.today().isoformat() else 0
        except (OSError, ValueError, KeyError, TypeError):
            return 0

    def spend(self) -> None:
        used = self._used()
        if used >= self.limit:
            raise QuotaExceededError(f"daily call budget of {self.limit} exhausted")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps({"day": self.today().isoformat(), "used": used + 1}), encoding="utf-8"
        )

    @property
    def calls_today(self) -> int:
        return self._used()

    @property
    def remaining(self) -> int:
        return self.limit - self._used()


@dataclass
class RateLimiter:
    """Keeps at least ``min_interval`` seconds between calls (clock and sleep are injectable)."""

    min_interval: float
    clock: Callable[[], float] = time.monotonic
    sleep: Callable[[float], None] = time.sleep
    _last: float | None = field(default=None, init=False)

    def wait(self) -> None:
        now = self.clock()
        if self._last is not None:
            delay = self._last + self.min_interval - now
            if delay > 0:
                self.sleep(delay)
                now = self.clock()
        self._last = now


def parse_json(text: str) -> Any:
    """JSON with exact decimals: ``121.56`` becomes ``Decimal('121.56')``, not a float."""
    try:
        return json.loads(text, parse_float=Decimal)
    except ValueError as error:
        raise ProviderError("provider returned invalid JSON") from error


def parse_day(text: str) -> date:
    """Accept ``YYYY-MM-DD`` and ``YYYY-MM-DD hh:mm:ss`` (only the date part is used)."""
    try:
        return date.fromisoformat(text[:10])
    except ValueError as error:
        raise ProviderError("provider returned an invalid date") from error
