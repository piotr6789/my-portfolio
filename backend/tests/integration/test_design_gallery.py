import re
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from myportfolio.web.design_gallery import color_token_names
from myportfolio.web.formatting import badge_tone

ROOT = Path(__file__).resolve().parents[3]
STATIC = ROOT / "frontend" / "static"
TEMPLATES = ROOT / "backend" / "src" / "myportfolio" / "web" / "templates"


def render(client: TestClient, source: str, **context: object) -> str:
    env = client.app.state.templates.env  # type: ignore[attr-defined]
    return str(env.from_string(source).render(**context))


def test_gallery_renders_every_section(client: TestClient) -> None:
    html = client.get("/design").text
    for section in (
        "colors",
        "typography",
        "pills",
        "stat",
        "segmented",
        "progress",
        "rows",
        "table",
        "loading",
        "states",
        "feedback",
        "icons",
    ):
        assert f'id="{section}"' in html, section


def test_gallery_shows_every_color_token_from_tokens_css(client: TestClient) -> None:
    html = client.get("/design").text
    names = color_token_names(STATIC / "css" / "tokens.css")
    assert len(names) >= 20
    for name in names:
        assert f"background: var(--{name})" in html


def test_pill_classes_and_signs(client: TestClient) -> None:
    source = '{% from "components/ui.html" import pill %}{{ pill(v) }}'
    gain = render(client, source, v=Decimal("10.05"))
    loss = render(client, source, v=Decimal("-4.44"))
    flat = render(client, source, v=Decimal("0"))
    assert "pill--gain" in gain
    assert "+10,05%" in gain
    assert "pill--loss" in loss
    assert "\N{MINUS SIGN}4,44%" in loss
    assert "pill--flat" in flat
    assert "0,00%" in flat


def test_segmented_marks_the_selected_option_and_wires_htmx(client: TestClient) -> None:
    source = (
        '{% from "components/ui.html" import segmented %}'
        '{{ segmented("Okres", [("1D","1D"),("1M","1M")], "1M", "/p", "#t", "#t") }}'
    )
    html = render(client, source)
    assert html.count('aria-pressed="true"') == 1
    assert 'aria-pressed="true"\n    hx-get="/p?period=1M"' in html
    assert 'hx-target="#t"' in html


def test_progress_is_accessible(client: TestClient) -> None:
    html = render(client, '{% from "components/ui.html" import progress %}{{ progress(62.4) }}')
    assert 'role="progressbar"' in html
    assert 'aria-valuenow="62"' in html


def test_ticker_badge_is_decorative_and_uses_a_stable_tone(client: TestClient) -> None:
    source = '{% from "components/ui.html" import ticker_badge %}{{ ticker_badge("WRLD") }}'
    html = render(client, source)
    assert 'aria-hidden="true"' in html
    assert f'data-tone="{badge_tone("WRLD")}"' in html


@pytest.mark.parametrize("ticker", ["A", "WRLD", "abcdef", "ZZZZZZ"])
def test_badge_tone_is_in_range_and_case_insensitive(ticker: str) -> None:
    assert 1 <= badge_tone(ticker) <= 6
    assert badge_tone(ticker) == badge_tone(ticker.lower())


def test_every_css_class_used_in_templates_is_defined() -> None:
    defined: set[str] = set()
    for css in (STATIC / "css").glob("*.css"):
        defined |= set(re.findall(r"\.([a-zA-Z][\w-]*)", css.read_text(encoding="utf-8")))
    used: set[str] = set()
    for template in TEMPLATES.rglob("*.html"):
        for attribute in re.findall(r'class="([^"]*)"', template.read_text(encoding="utf-8")):
            static_part = re.sub(r"\{%.*?%\}", " ", attribute)  # drop Jinja statements
            static_part = re.sub(r"\S*\{\{.*?\}\}\S*", " ", static_part)  # drop dynamic classes
            used |= set(static_part.split())
    assert used - defined == set()


def test_toast_region_and_all_used_icons_exist(client: TestClient) -> None:
    html = client.get("/design").text
    assert 'class="toast-region"' in html
    symbols = set(re.findall(r'<symbol id="([\w-]+)"', html))
    used = set(re.findall(r'<use href="#([\w-]+)"', html))
    assert used <= symbols


def test_icon_set_stays_small(client: TestClient) -> None:
    symbols = re.findall(r'<symbol id="([\w-]+)"', client.get("/").text)
    assert len(symbols) <= 12  # icon policy: very few icons (docs/design/README.md)


def test_charts_are_accessible_and_self_contained(client: TestClient) -> None:
    html = client.get("/design").text
    assert html.count('role="img"') >= 3 + 9  # three charts plus the icons
    assert 'aria-label="Struktura portfela' in html
    assert 'aria-label="Wartość portfela w ciągu ostatnich 60 dni"' in html
    assert 'id="area-gallery"' in html
    assert 'fill="url(#area-gallery)"' in html


def test_area_chart_embeds_a_valid_series_for_the_tooltip(client: TestClient) -> None:
    import json

    html = client.get("/design").text
    raw = re.search(r"data-series='([^']+)'", html)
    assert raw is not None
    series = json.loads(raw.group(1).replace("&#34;", '"'))
    assert len(series) == 60
    assert {"x", "y", "label", "value"} <= set(series[0])
    assert series[0]["label"] == "01.10.2026"


def test_donut_renders_one_segment_and_chip_per_nonzero_value(client: TestClient) -> None:
    html = client.get("/design").text
    assert html.count('class="donut-seg"') == 5
    assert html.count('class="donut-chip"') == 5
    assert "25%" in html


def test_bars_skip_zero_months(client: TestClient) -> None:
    html = client.get("/design").text
    assert html.count('class="bar"') + html.count("bar bar--current") == 9  # 12 months, 3 zero
