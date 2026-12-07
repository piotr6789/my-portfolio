"""WCAG 2.2 AA contrast of the design tokens, in both themes (docs/design/README.md)."""

import re
from pathlib import Path

import pytest

TOKENS = Path(__file__).parents[3] / "frontend/static/css/tokens.css"
PAIR = re.compile(r"--([\w-]+):\s*light-dark\((#[0-9A-Fa-f]{6}),\s*(#[0-9A-Fa-f]{6})\)")


def load() -> dict[str, tuple[str, str]]:
    return {n: (a, b) for n, a, b in PAIR.findall(TOKENS.read_text(encoding="utf-8"))}


def luminance(hex_color: str) -> float:
    channels = [int(hex_color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def ratio(a: str, b: str) -> float:
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


# (foreground, background, minimum ratio): 4.5 for text, 3 for large text and UI graphics
TEXT_PAIRS = [
    ("text", "bg", 4.5),
    ("text", "surface", 4.5),
    ("text", "surface-2", 4.5),
    ("text-muted", "bg", 4.5),
    ("text-muted", "surface", 4.5),
    ("text-muted", "surface-2", 4.5),
    ("on-primary", "primary", 4.5),
    ("on-primary-soft", "primary-soft", 4.5),
    ("primary", "surface", 4.5),
    ("gain", "gain-soft", 4.5),
    ("gain", "surface", 4.5),
    ("loss", "loss-soft", 4.5),
    ("loss", "surface", 4.5),
]


@pytest.mark.parametrize("theme", [0, 1], ids=["light", "dark"])
@pytest.mark.parametrize(("fg", "bg", "minimum"), TEXT_PAIRS)
def test_text_contrast(theme: int, fg: str, bg: str, minimum: float) -> None:
    tokens = load()
    assert ratio(tokens[fg][theme], tokens[bg][theme]) >= minimum, f"{fg} on {bg}"


def test_the_tokens_were_found() -> None:
    assert {"text", "bg", "primary", "gain", "loss"} <= set(load())
