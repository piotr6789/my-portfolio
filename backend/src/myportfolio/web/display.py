"""The currency the owner views results in (PLN, USD or EUR).

The whole portfolio is computed in that currency: every purchase, payment and past valuation is
converted at the rate of its own day (``domain.fx.InCurrency``), so a result in zloty includes the
exchange rate's moves and the same result in dollars does not. Amounts in an instrument's or
account's own currency are never converted. The tax estimate and the IKE limits are always in PLN.

The choice is a cookie; a context variable carries it to the view builders and template filters for
the duration of one request."""

from contextvars import ContextVar
from decimal import Decimal
from urllib.parse import urlsplit

from myportfolio.domain.money import Currency, Money

COOKIE = "display_currency"
CHOICES = (Currency.PLN, Currency.USD, Currency.EUR)
MAX_AGE = 60 * 60 * 24 * 365


_current: ContextVar[Currency] = ContextVar("display", default=Currency.PLN)


def set_display(currency: Currency) -> None:
    _current.set(currency)


def current() -> Currency:
    return _current.get()


def parse_currency(code: str | None) -> Currency:
    """An unknown or missing code means PLN."""
    if code is not None:
        for choice in CHOICES:
            if choice.value == code.upper():
                return choice
    return Currency.PLN


def shown(amount: Decimal) -> Money:
    """A figure computed by the engine, which already works in the viewing currency."""
    return Money(amount, _current.get())


def safe_next(target: str | None) -> str:
    """Only a relative path on this site is a valid place to return to."""
    if not target:
        return "/"
    parts = urlsplit(target)
    if parts.scheme or parts.netloc or not target.startswith("/") or target.startswith("//"):
        return "/"
    return target
