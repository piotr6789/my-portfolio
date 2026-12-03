"""Integrity of the committed demo snapshot (backend/src/myportfolio/demo/snapshot.json)."""

import re
from collections import Counter
from datetime import date
from decimal import Decimal

import pytest

from myportfolio.demo.snapshot import DEFAULT_SNAPSHOT_PATH, Snapshot, load_snapshot
from myportfolio.demo.universe import UNIVERSE


@pytest.fixture(scope="module")
def snap() -> Snapshot:
    return load_snapshot()


def test_the_snapshot_contains_exactly_the_demo_universe(snap: Snapshot) -> None:
    assert {i.symbol for i in snap.instruments} == {s.symbol for s in UNIVERSE}


def test_it_is_dated_and_has_a_short_price_history(snap: Snapshot) -> None:
    assert snap.as_of == date(2026, 11, 27)
    for instrument in snap.instruments:
        assert 5 <= len(instrument.closes) <= 10
        assert max(instrument.closes) == snap.as_of  # clipped to the common date


def test_instrument_groups_match_the_roadmap(snap: Snapshot) -> None:
    kinds = Counter(i.kind for i in snap.instruments)
    assert kinds["etf"] == 8 + 3  # plus the crypto ETFs
    assert kinds["future"] == 8
    assert kinds["stock"] == 8 + 8 + 5 + 5  # US, PL, Europe and crypto stocks
    assert Counter(i.country for i in snap.instruments if i.kind == "stock")["PL"] == 8


def test_london_is_in_pence_and_prices_are_plausible_for_that(snap: Snapshot) -> None:
    for symbol in ("SHEL", "AZN"):
        instrument = snap.instrument(symbol)
        assert (instrument.currency, instrument.price_unit) == ("GBP", "minor")
        assert instrument.close_on(snap.as_of) > 1000  # pence, not pounds


def test_only_futures_are_synthetic_and_they_track_their_underlying(snap: Snapshot) -> None:
    for instrument in snap.instruments:
        assert instrument.synthetic == (instrument.kind == "future")
        if instrument.kind == "future":
            assert instrument.underlying is not None
            underlying = snap.instrument(instrument.underlying)
            for day, price in instrument.closes.items():
                assert price >= underlying.closes[day]
                assert price <= underlying.closes[day] * Decimal("1.02")  # carry is small
            assert instrument.multiplier is not None
            assert instrument.expiry == date(2026, 12, 18)


def test_fx_rates_are_available_and_plausible(snap: Snapshot) -> None:
    assert set(snap.fx) == {"USD", "EUR", "GBP"}
    for rate in (snap.fx_rate(c, snap.as_of) for c in snap.fx):
        assert Decimal("2") < rate < Decimal("8")
    assert snap.fx_rate("GBP", snap.as_of) > snap.fx_rate("EUR", snap.as_of)


def test_the_file_is_small_and_contains_no_secrets() -> None:
    text = DEFAULT_SNAPSHOT_PATH.read_text(encoding="utf-8")
    assert len(text) < 100_000
    assert not re.search(r"(api[_-]?key|token|apikey)", text, re.IGNORECASE)
