"""The currency the owner views results in (PLN, USD or EUR).

Services compute portfolio values in PLN (NBP policy, docs/03). For viewing, every PLN figure is
converted at the *current* rate (the latest NBP rate at the as-of date), so history and gains read
in one consistent currency. Amounts in an instrument's or account's own currency (prices, cash per
currency) are never converted, and percentages stay what the engine computed (in PLN terms).

The choice is a cookie; a context variable carries it to the view builders and template filters for
the duration of one request."""

from contextvars import ContextVar
from dataclasses import dataclass
from decimal import Decimal
from urllib.parse import urlsplit

from myportfolio.domain.money import Currency, Money

COOKIE = "display_currency"
CHOICES = (Currency.PLN, Currency.USD, Currency.EUR)
MAX_AGE = 60 * 60 * 24 * 365


@dataclass(frozen=True)
class Display:
    currency: Currency
    rate: Decimal  # PLN per one unit of ``currency`` (1 for PLN)


PLN_DISPLAY = Display(Currency.PLN, Decimal(1))
_current: ContextVar[Display] = ContextVar("display", default=PLN_DISPLAY)


def set_display(display: Display) -> None:
    _current.set(display)


def current() -> Display:
    return _current.get()


def parse_currency(code: str | None) -> Currency:
    """An unknown or missing code means PLN."""
    if code is not None:
        for choice in CHOICES:
            if choice.value == code.upper():
                return choice
    return Currency.PLN


def from_pln(amount: Decimal) -> Money:
    """A PLN amount as the money to show: converted at the current rate unless viewing in PLN."""
    display = _current.get()
    if display.currency is Currency.PLN:
        return Money(amount, Currency.PLN)
    return Money(amount / display.rate, display.currency)


def safe_next(target: str | None) -> str:
    """Only a relative path on this site is a valid place to return to."""
    if not target:
        return "/"
    parts = urlsplit(target)
    if parts.scheme or parts.netloc or not target.startswith("/") or target.startswith("//"):
        return "/"
    return target
