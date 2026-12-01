from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from myportfolio.demo.snapshot import (
    DemoInstrument,
    Snapshot,
    dump_snapshot,
    future_price,
    load_snapshot,
)

D = Decimal
DAY = date(2026, 11, 27)


def instrument(symbol: str = "AAA", closes: dict[date, Decimal] | None = None) -> DemoInstrument:
    return DemoInstrument(
        symbol=symbol,
        name="Alpha",
        kind="stock",
        country="PL",
        exchange="GPW",
        currency="PLN",
        price_unit="major",
        provider="eodhd",
        provider_symbol=f"{symbol}.WAR",
        synthetic=False,
        closes={DAY: D("10.5")} if closes is None else closes,
    )


def snapshot(**overrides: object) -> Snapshot:
    data: dict[str, object] = {
        "as_of": DAY,
        "generated_at": "2026-12-01T00:00:00Z",
        "note": "n",
        "fx": {"USD": {date(2026, 11, 26): D("4.0"), DAY: D("4.1")}},
        "instruments": [instrument()],
    }
    data.update(overrides)
    return Snapshot.model_validate(data)


class TestFuturePrice:
    def test_at_expiry_the_future_equals_spot(self) -> None:
        assert future_price(D("100"), date(2026, 12, 18), date(2026, 12, 18)) == D("100.00")

    def test_after_expiry_there_is_no_negative_carry(self) -> None:
        assert future_price(D("100"), date(2027, 1, 5), date(2026, 12, 18)) == D("100.00")

    def test_cost_of_carry_over_one_year_is_the_rate(self) -> None:
        assert future_price(D("100"), date(2026, 1, 1), date(2027, 1, 1)) == D("105.00")

    def test_price_converges_to_spot_as_expiry_approaches(self) -> None:
        expiry = date(2026, 12, 18)
        prices = [future_price(D("250"), date(2026, 11, d), expiry) for d in (20, 23, 24, 25, 26)]
        assert prices == sorted(prices, reverse=True)
        assert all(price >= D("250") for price in prices)

    def test_rounds_half_up_to_cents(self) -> None:
        assert future_price(D("10.005"), date(2026, 12, 18), date(2026, 12, 18)) == D("10.01")


class TestModel:
    def test_valid_snapshot_and_lookups(self) -> None:
        snap = snapshot()
        assert snap.instrument("AAA").close_on(DAY) == D("10.5")
        with pytest.raises(StopIteration):
            snap.instrument("NOPE")

    def test_instrument_needs_positive_closes(self) -> None:
        with pytest.raises(ValidationError, match="at least one close"):
            instrument(closes={})
        with pytest.raises(ValidationError, match="positive"):
            instrument(closes={DAY: D("0")})

    def test_duplicate_symbols_are_rejected(self) -> None:
        with pytest.raises(ValidationError, match="duplicate"):
            snapshot(instruments=[instrument("AAA"), instrument("AAA")])

    def test_every_instrument_must_have_a_close_on_the_as_of_date(self) -> None:
        with pytest.raises(ValidationError, match="no close on the as-of date for: BBB"):
            snapshot(
                instruments=[instrument("AAA"), instrument("BBB", {date(2026, 11, 26): D("1")})]
            )

    def test_fx_needs_a_rate_on_or_before_the_as_of_date(self) -> None:
        with pytest.raises(ValidationError, match="USD"):
            snapshot(fx={"USD": {date(2026, 12, 1): D("4")}})

    def test_fx_rate_uses_the_last_published_rate_before_the_day(self) -> None:
        snap = snapshot()
        assert snap.fx_rate("USD", DAY) == D("4.1")
        assert snap.fx_rate("USD", date(2026, 11, 28)) == D("4.1")  # weekend: last published
        assert snap.fx_rate("USD", date(2026, 11, 26)) == D("4.0")
        assert snap.fx_rate("PLN", DAY) == 1
        with pytest.raises(KeyError, match="USD"):
            snap.fx_rate("USD", date(2026, 11, 1))

    def test_dump_and_load_round_trip_keeps_exact_decimals(self, tmp_path: Path) -> None:
        path = tmp_path / "snap.json"
        original = snapshot(instruments=[instrument(closes={DAY: D("358.54001")})])
        dump_snapshot(original, path)
        loaded = load_snapshot(path)
        assert loaded == original
        assert loaded.instrument("AAA").close_on(DAY) == D("358.54001")
