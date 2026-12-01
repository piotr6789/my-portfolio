from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from myportfolio.domain.price_units import PriceUnit, to_major, to_minor


def test_major_unit_is_unchanged() -> None:
    assert to_major(Decimal("123.45"), PriceUnit.MAJOR) == Decimal("123.45")


def test_gbx_pence_to_pounds() -> None:
    # Rolls-Royce style quote: 400 pence is 4 pounds, not 400 pounds.
    assert to_major(Decimal("400"), PriceUnit.MINOR) == Decimal("4")
    assert to_major(Decimal("1234.5"), PriceUnit.MINOR) == Decimal("12.345")


def test_pounds_to_pence() -> None:
    assert to_minor(Decimal("4"), PriceUnit.MINOR) == Decimal("400")
    assert to_minor(Decimal("4"), PriceUnit.MAJOR) == Decimal("4")


def test_float_is_rejected() -> None:
    with pytest.raises(TypeError, match="float"):
        to_major(1.5, PriceUnit.MINOR)  # type: ignore[arg-type]


@given(
    st.decimals(min_value=Decimal("0"), max_value=Decimal("1000000"), places=4, allow_nan=False),
    st.sampled_from(list(PriceUnit)),
)
def test_round_trip(value: Decimal, unit: PriceUnit) -> None:
    assert to_minor(to_major(value, unit), unit) == value
