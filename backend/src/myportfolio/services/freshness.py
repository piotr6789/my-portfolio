"""How trustworthy the shown prices are: fresh, stale, or the last refresh went wrong.

Pure rules plus a tiny in-memory record of refresh outcomes, so the screens can say "prices from
14:05" or "the provider is rate-limited" instead of silently showing old numbers."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

STALE_AFTER = timedelta(hours=36)  # a full refresh runs daily, weekends included


class Level(StrEnum):
    FRESH = "fresh"
    STALE = "stale"
    PROBLEM = "problem"  # the latest refresh failed and nothing newer succeeded
    NONE = "none"  # no prices were ever fetched


class ErrorKind(StrEnum):
    QUOTA = "quota"
    PROVIDER = "provider"
    NETWORK = "network"


MESSAGES = {
    ErrorKind.QUOTA: "Dostawca cen wyczerpał dzienny limit darmowego planu. Odświeżymy ceny jutro.",
    ErrorKind.PROVIDER: "Dostawca cen nie odpowiada poprawnie. Pokazujemy ostatnie znane ceny.",
    ErrorKind.NETWORK: "Brak połączenia z dostawcą cen. Pokazujemy ostatnie znane ceny.",
}


@dataclass(frozen=True)
class Freshness:
    level: Level
    updated_at: datetime | None
    message: str | None = None

    @property
    def needs_attention(self) -> bool:
        return self.level in (Level.STALE, Level.PROBLEM)


@dataclass
class RefreshHealth:
    """Outcome of the most recent price refreshes, kept in memory for the running app."""

    last_ok: datetime | None = None
    last_error: datetime | None = None
    last_error_kind: ErrorKind | None = None

    def ok(self, at: datetime) -> None:
        self.last_ok = at

    def failed(self, kind: ErrorKind, at: datetime) -> None:
        self.last_error, self.last_error_kind = at, kind


def assess(stored_at: datetime | None, health: RefreshHealth | None, now: datetime) -> Freshness:
    """``stored_at`` is when the stored prices were last written (survives restarts)."""
    updated = max((t for t in (stored_at, health.last_ok if health else None) if t), default=None)
    failed_after = health and health.last_error and (updated is None or health.last_error > updated)
    if health and failed_after and health.last_error_kind:
        return Freshness(Level.PROBLEM, updated, MESSAGES[health.last_error_kind])
    if updated is None:
        return Freshness(Level.NONE, None)
    if now - updated > STALE_AFTER:
        return Freshness(
            Level.STALE, updated, "Ceny są starsze niż doba. Odśwież je na ekranie importu."
        )
    return Freshness(Level.FRESH, updated)
