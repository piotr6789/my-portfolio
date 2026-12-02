"""Jinja2 environment shared by all HTML routes."""

from pathlib import Path

from fastapi.templating import Jinja2Templates

from myportfolio.domain.money import Currency, Money
from myportfolio.web import formatting

TEMPLATES_DIR = Path(__file__).parent / "templates"

NAV_ITEMS = (
    {"key": "dashboard", "label": "Pulpit", "href": "/", "icon": "i-grid"},
    {"key": "sleeves", "label": "Portfele", "href": "/sleeves", "icon": "i-pie"},
    {"key": "accounts", "label": "Konta", "href": "/accounts", "icon": "i-wallet"},
    {"key": "settings", "label": "Ustawienia", "href": "/settings", "icon": "i-sliders"},
)


def build_templates(version: str) -> Jinja2Templates:
    templates = Jinja2Templates(directory=TEMPLATES_DIR)
    env = templates.env
    env.filters.update(
        num=formatting.format_number,
        money=formatting.format_money,
        smoney=formatting.format_signed_money,
        pct=formatting.format_percent,
        pp=formatting.format_points,
        date=formatting.format_date,
        signclass=formatting.sign_class,
        tone=formatting.badge_tone,
        spln=lambda value: formatting.format_signed_money(Money(value, Currency.PLN)),
        pln=lambda value: formatting.format_money(Money(value, Currency.PLN)),
    )
    env.globals["asset"] = lambda path: f"/static/{path}?v={version}"
    env.globals["nav_items"] = NAV_ITEMS
    env.globals["app_version"] = version
    return templates
