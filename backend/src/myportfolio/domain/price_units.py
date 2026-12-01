"""Price units: some exchanges quote in a minor unit (London: GBX pence, not GBP pounds).

The unit is an explicit per-instrument attribute and is never guessed from magnitude.
Conversion happens once, at the provider/importer boundary.
"""

from decimal import Decimal
from enum import Enum


class PriceUnit(Enum):
    MAJOR = Decimal(1)  # quoted in the currency itself (GBP, USD, EUR, PLN)
    MINOR = Decimal(100)  # quoted in 1/100 of the currency (GBX)


def _check(value: Decimal) -> None:
    if isinstance(value, float):
        raise TypeError("float is not allowed for prices; use Decimal or str")


def to_major(price: Decimal, unit: PriceUnit) -> Decimal:
    """Convert a quoted price to the major currency unit (e.g. 400 GBX -> 4 GBP)."""
    _check(price)
    return price / unit.value


def to_minor(price: Decimal, unit: PriceUnit) -> Decimal:
    """Inverse of :func:`to_major`."""
    _check(price)
    return price * unit.value
