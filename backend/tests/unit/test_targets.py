import itertools
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from myportfolio.domain.targets import target_gap, validate_targets
from myportfolio.web.formatting import format_points
from myportfolio.web.settings_view import parse_percent

D = Decimal


def test_under_target_means_buying() -> None:
    gap = target_gap(D(40), D(50), D(200_000))
    assert gap.deviation_pp == D(-10)
    assert gap.rebalance_pln == D(20_000)


def test_over_target_means_selling() -> None:
    gap = target_gap(D(60), D(50), D(100_000))
    assert gap.deviation_pp == D(10)
    assert gap.rebalance_pln == D(-10_000)


def test_on_target_needs_nothing() -> None:
    gap = target_gap(D("33.3"), D("33.3"), D(123_456))
    assert (gap.deviation_pp, gap.rebalance_pln) == (D(0), D(0))


def shares(n: int) -> st.SearchStrategy[list[Decimal]]:
    """``n`` non-negative percentages with two decimals that add up to exactly 100."""
    return st.lists(st.integers(0, 10_000), min_size=n - 1, max_size=n - 1).map(
        lambda cuts: _split(sorted(cuts))
    )


def _split(cuts: list[int]) -> list[Decimal]:
    edges = [0, *cuts, 10_000]
    return [Decimal(b - a) / 100 for a, b in itertools.pairwise(edges)]


@given(weights=shares(3), targets=shares(3), total=st.integers(1, 10**9))
def test_gaps_of_a_whole_portfolio_cancel_out(
    weights: list[Decimal], targets: list[Decimal], total: int
) -> None:
    gaps = [target_gap(w, t, D(total)) for w, t in zip(weights, targets, strict=True)]
    assert sum((g.deviation_pp for g in gaps), D(0)) == 0
    assert abs(sum((g.rebalance_pln for g in gaps), D(0))) < D("1e-9")


@given(targets=shares(3))
def test_any_split_that_adds_up_is_valid(targets: list[Decimal]) -> None:
    validate_targets(dict(zip(("core", "satellite", "contracts"), targets, strict=True)))


@pytest.mark.parametrize(
    "targets",
    [
        {"core": D(50), "satellite": D(40)},
        {"core": D(60), "satellite": D(60)},
        {"core": D(110), "satellite": D(-10)},
        {"core": D("33.3"), "satellite": D("33.3"), "contracts": D("33.3")},
    ],
)
def test_targets_that_do_not_add_up_or_leave_the_range_are_refused(
    targets: dict[str, Decimal],
) -> None:
    with pytest.raises(ValueError, match=r"przedziale|sumować"):
        validate_targets(targets)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", D(0)),
        ("   ", D(0)),
        ("50", D(50)),
        ("33,5", D("33.5")),
        (" 12.25 ", D("12.25")),
        ("40%", D(40)),
        ("0", D(0)),
    ],
)
def test_percent_input_accepts_polish_and_english_notation(text: str, expected: Decimal) -> None:
    assert parse_percent(text) == expected


@pytest.mark.parametrize("text", ["abc", "1e2x", "NaN", "Infinity", "-"])
def test_percent_input_rejects_garbage(text: str) -> None:
    with pytest.raises(ValueError, match="nie jest liczbą"):
        parse_percent(text)


def test_points_are_shown_with_a_sign_and_a_unit() -> None:
    assert format_points(D("7.34")) == "+7,3\N{NO-BREAK SPACE}pp"
    assert format_points(D("-7.34")) == "\N{MINUS SIGN}7,3\N{NO-BREAK SPACE}pp"
