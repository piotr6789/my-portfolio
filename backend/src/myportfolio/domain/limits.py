"""Yearly IKE contribution limits in PLN.

2026 matches the remaining-limit figure the broker shows (verified by the owner against the broker's
screen); other years are unverified. A year missing here simply has no limit shown, so add the new
year's figure when the Ministry of Finance publishes it."""

from decimal import Decimal

IKE_YEARLY_LIMIT_PLN = {2025: Decimal("26019"), 2026: Decimal("28260")}
