"""Template glue for the data-freshness notice."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from fastapi import Request

from myportfolio.db.market import market_updated_at
from myportfolio.db.session import session_scope
from myportfolio.services.freshness import Freshness, assess

WARSAW = ZoneInfo("Europe/Warsaw")


def freshness_for(request: Request) -> Freshness | None:
    """``None`` in demo mode (it has its own banner) or when there is no database."""
    state = request.app.state
    if state.settings.demo_mode or not hasattr(state, "db"):
        return None
    try:
        with session_scope(state.db) as session:
            stored = market_updated_at(session)
    except Exception:  # an unreadable database is reported by /ready, not by every page
        stored = None
    return assess(stored, state.refresh_health, datetime.now(UTC))


def updated_label(freshness: Freshness) -> str:
    """ "dziś 14:05" or "02.12 14:05" in Warsaw time."""
    if freshness.updated_at is None:
        return "brak"
    local = freshness.updated_at.astimezone(WARSAW)
    today = datetime.now(WARSAW).date()
    if local.date() == today:
        return f"dziś {local:%H:%M}"
    return f"{local:%d.%m %H:%M}"
