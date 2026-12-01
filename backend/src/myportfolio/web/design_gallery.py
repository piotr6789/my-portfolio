"""Data for the /design component gallery: sample content and the live list of color tokens."""

import re
from decimal import Decimal
from pathlib import Path

from myportfolio.domain.money import Currency, Money

COLOR_TOKEN = re.compile(r"--([\w-]+):\s*light-dark\(\s*#[0-9A-Fa-f]{6}")

PERIODS = (("1D", "1D"), ("1W", "1W"), ("1M", "1M"), ("3M", "3M"), ("1Y", "1Y"))

# Generic sample positions (not the owner's holdings).
SAMPLE_POSITIONS = (
    {
        "ticker": "WRLD",
        "name": "Global equity ETF",
        "value": Money.of("48250.40", Currency.PLN),
        "weight": Decimal("25.2"),
        "change": Decimal("9.10"),
    },
    {
        "ticker": "TECH",
        "name": "Technology select ETF",
        "value": Money.of("32110.00", Currency.PLN),
        "weight": Decimal("23.3"),
        "change": Decimal("10.28"),
    },
    {
        "ticker": "BANK",
        "name": "Polish bank stock",
        "value": Money.of("9840.75", Currency.PLN),
        "weight": Decimal("5.1"),
        "change": Decimal("-4.44"),
    },
    {
        "ticker": "ENRG",
        "name": "Energy company",
        "value": Money.of("6120.00", Currency.PLN),
        "weight": Decimal("3.2"),
        "change": Decimal("0"),
    },
)


def color_token_names(tokens_css: Path) -> list[str]:
    """All color tokens defined with light-dark(), in file order (so the gallery never drifts)."""
    return COLOR_TOKEN.findall(tokens_css.read_text())
