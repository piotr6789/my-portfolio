"""Target allocation: how far each sleeve is from the owner's target and what it would take to
get back. Pure arithmetic on percentages; the weights are shares of total portfolio value."""

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal

HUNDRED = Decimal(100)


@dataclass(frozen=True)
class TargetGap:
    target_pct: Decimal
    deviation_pp: Decimal  # actual minus target, in percentage points (positive: over target)
    rebalance_pln: Decimal  # amount to buy (positive) or sell (negative) to reach the target


def target_gap(weight_pct: Decimal, target_pct: Decimal, total_pln: Decimal) -> TargetGap:
    return TargetGap(
        target_pct=target_pct,
        deviation_pp=weight_pct - target_pct,
        rebalance_pln=(target_pct - weight_pct) / HUNDRED * total_pln,
    )


def validate_targets(targets: Mapping[str, Decimal]) -> None:
    """The targets of all sleeves must be non-negative, at most 100 each, and add up to 100."""
    if any(p < 0 or p > HUNDRED for p in targets.values()):
        raise ValueError("Każdy cel musi mieścić się w przedziale od 0 do 100%.")
    if sum(targets.values(), Decimal(0)) != HUNDRED:
        raise ValueError("Cele wszystkich portfeli muszą sumować się do 100%.")
