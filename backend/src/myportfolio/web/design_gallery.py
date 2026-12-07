"""Data for the /design component gallery: sample content and the live list of color tokens."""

import math
import re
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from myportfolio.domain.money import Currency, Money
from myportfolio.web.formatting import format_date, format_money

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
    return COLOR_TOKEN.findall(tokens_css.read_text(encoding="utf-8"))


# Sample data for the chart gallery (synthetic).
DONUT_LABELS = ("WRLD", "TECH", "BANK", "ENRG", "OTHR")
DONUT_VALUES = (Decimal("25.2"), Decimal("23.3"), Decimal("5.1"), Decimal("3.2"), Decimal("43.2"))
DONUT_TONES = (1, 2, 3, 4, 6)
MONTHS = ("sty", "lut", "mar", "kwi", "maj", "cze", "lip", "sie", "wrz", "paź", "lis", "gru")
DIVIDENDS = tuple(Decimal(v) for v in (120, 0, 340, 90, 410, 150, 80, 0, 520, 210, 180, 0))


def sample_value_series(
    points: int = 60, start: date = date(2026, 10, 1)
) -> tuple[list[str], list[Decimal], list[str]]:
    """Deterministic, gently rising series with a wave: (date labels, values, formatted values)."""
    labels, values, texts = [], [], []
    for i in range(points):
        value = Decimal(100_000 + i * 350) + Decimal(round(4_000 * math.sin(i / 5)))
        labels.append(format_date(start + timedelta(days=i)))
        values.append(value)
        texts.append(format_money(Money(value, Currency.PLN)))
    return labels, values, texts
