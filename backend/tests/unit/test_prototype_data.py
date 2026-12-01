from decimal import Decimal

import pytest

from myportfolio.web.prototype_data import (
    DEFAULT_PERIOD,
    PERIOD_KEYS,
    build_dashboard,
    period_return,
)

CENT = Decimal("0.01")


@pytest.mark.parametrize("period", PERIOD_KEYS)
class TestConsistency:
    def test_sleeves_add_up_to_the_total(self, period: str) -> None:
        view = build_dashboard(period)
        assert sum((s.value.amount for s in view.sleeves), Decimal(0)) == view.total.amount
        assert sum((s.change.amount for s in view.sleeves), Decimal(0)) == view.change.amount

    def test_accounts_add_up_to_the_total(self, period: str) -> None:
        view = build_dashboard(period)
        assert sum((a.value.amount for a in view.accounts), Decimal(0)) == view.total.amount

    def test_weights_add_up_to_about_one_hundred_percent(self, period: str) -> None:
        view = build_dashboard(period)
        for group in (view.sleeves, view.accounts, view.positions):
            assert abs(sum(item.weight for item in group) - 100) <= Decimal("0.05")

    def test_total_return_matches_total_change(self, period: str) -> None:
        view = build_dashboard(period)
        start = view.total.amount - view.change.amount
        assert view.return_pct == (view.change.amount / start * 100).quantize(CENT)

    def test_each_position_change_matches_its_return(self, period: str) -> None:
        for position in build_dashboard(period).positions:
            start = position.value.amount - position.change.amount
            implied = position.change.amount / start * 100
            assert implied == pytest.approx(position.return_pct, abs=Decimal("0.02"))

    def test_series_starts_before_the_change_and_ends_at_the_total(self, period: str) -> None:
        view = build_dashboard(period)
        first, last = view.area_series[0], view.area_series[-1]
        assert (
            last["value"]
            == f"{view.total.amount:,.2f}".replace(",", "\u00a0").replace(".", ",") + "\u00a0zł"
        )
        assert first["x"] == 0
        assert len(view.area_series) >= 24

    def test_donut_has_a_chip_label_for_every_segment(self, period: str) -> None:
        view = build_dashboard(period)
        assert len(view.donut.segments) == len(view.donut_labels) == 6
        assert view.donut_aria.startswith("Struktura portfela: ")


def test_total_value_does_not_depend_on_the_period() -> None:
    assert len({build_dashboard(p).total.amount for p in PERIOD_KEYS}) == 1


def test_longer_periods_move_more_than_shorter_ones() -> None:
    day = abs(build_dashboard("1D").return_pct)
    year = abs(build_dashboard("1Y").return_pct)
    assert year > day


def test_positions_are_sorted_by_value_descending() -> None:
    values = [p.value.amount for p in build_dashboard().positions]
    assert values == sorted(values, reverse=True)


def test_data_is_deterministic() -> None:
    assert build_dashboard("3M") == build_dashboard("3M")


def test_default_period_and_unknown_period() -> None:
    assert build_dashboard().period == DEFAULT_PERIOD == "1M"
    with pytest.raises(ValueError, match="unknown period"):
        build_dashboard("5Y")


def test_period_return_is_stable_and_scales_with_the_period() -> None:
    assert period_return(Decimal("10"), "XYZ", "1Y") == Decimal("10.00")
    assert period_return(Decimal("10"), "XYZ", "1M") == period_return(Decimal("10"), "XYZ", "1M")
