"""What the tooltip of a donut slice says: the full name and the result on it."""

from dataclasses import dataclass
from decimal import Decimal

from myportfolio.domain.money import Money
from myportfolio.web.formatting import format_percent, format_signed_money, sign_class


@dataclass(frozen=True)
class SliceTip:
    name: str
    result: str = ""
    sign: str = "flat"


def result_tip(name: str, result: Money, return_pct: Decimal | None) -> SliceTip:
    text = format_signed_money(result)
    if return_pct is not None:
        text += f" ({format_percent(return_pct, 1, signed=True)})"
    return SliceTip(name, text, sign_class(result.amount))
