from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from myportfolio.demo.fetch import (
    SnapshotError,
    assemble_snapshot,
    build_snapshot,
    collect_series,
    common_as_of,
)
from myportfolio.demo.universe import (
    MAJOR,
    MINOR,
    PROVIDER_EODHD,
    PROVIDER_SYNTHETIC,
    PROVIDER_TWELVE_DATA,
    InstrumentSpec,
)
from myportfolio.providers.base import (
    DailyClose,
    NotFoundError,
    PriceSeries,
    ProviderError,
    QuotaExceededError,
)

D = Decimal
START, END = date(2026, 11, 20), date(2026, 11, 30)
NOV26, NOV27, NOV30 = date(2026, 11, 26), date(2026, 11, 27), date(2026, 11, 30)


def spec(symbol: str, provider: str, **kw: object) -> InstrumentSpec:
    defaults: dict[str, object] = {
        "name": symbol,
        "kind": "stock",
        "country": "US",
        "currency": "USD",
        "price_unit": MAJOR,
        "provider": provider,
        "provider_symbol": symbol,
    }
    defaults.update(kw)
    return InstrumentSpec(symbol=symbol, **defaults)  # type: ignore[arg-type]


def series(symbol: str, *days: tuple[date, str], currency: str | None = None) -> PriceSeries:
    return PriceSeries(symbol, tuple(DailyClose(d, D(p)) for d, p in days), currency=currency)


class FakeSource:
    def __init__(self, responses: dict[str, PriceSeries | Exception]) -> None:
        self.responses = responses
        self.calls: list[str] = []

    def daily_closes(self, symbol: str, start: date, end: date) -> PriceSeries:
        self.calls.append(symbol)
        outcome = self.responses[symbol]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class FakeFx:
    def rates(self, currency: str, start: date, end: date) -> dict[date, Decimal]:
        return {NOV26: D("4.0"), NOV27: D("4.1"), NOV30: D("4.2")}


class TestCollect:
    def test_fetches_then_serves_repeat_runs_from_the_cache(self, tmp_path: Path) -> None:
        source = FakeSource({"AAA": series("AAA", (NOV27, "10.5"), currency="USD")})
        specs = [spec("AAA", PROVIDER_TWELVE_DATA)]
        logs: list[str] = []
        first = collect_series(
            specs, {PROVIDER_TWELVE_DATA: source}, START, END, tmp_path, logs.append
        )
        second = collect_series(
            specs, {PROVIDER_TWELVE_DATA: source}, START, END, tmp_path, logs.append
        )
        assert first.series["AAA"] == second.series["AAA"]
        assert source.calls == ["AAA"]  # the second run made no call
        assert logs == ["fetched AAA", "cache  AAA"]

    def test_a_not_found_answer_is_cached_so_the_billed_call_is_not_repeated(
        self, tmp_path: Path
    ) -> None:
        source = FakeSource({"ZZZ": NotFoundError("no ticker")})
        specs = [spec("ZZZ", PROVIDER_EODHD)]
        for _ in range(2):
            result = collect_series(specs, {PROVIDER_EODHD: source}, START, END, tmp_path)
            assert "ZZZ" in result.failures
        assert source.calls == ["ZZZ"]
        assert "(cached)" in result.failures["ZZZ"]

    def test_transient_errors_are_not_cached(self, tmp_path: Path) -> None:
        source = FakeSource({"AAA": ProviderError("boom")})
        specs = [spec("AAA", PROVIDER_EODHD)]
        collect_series(specs, {PROVIDER_EODHD: source}, START, END, tmp_path)
        collect_series(specs, {PROVIDER_EODHD: source}, START, END, tmp_path)
        assert source.calls == ["AAA", "AAA"]

    def test_quota_exhaustion_stops_that_provider_but_not_the_other(self, tmp_path: Path) -> None:
        eodhd = FakeSource({"A": QuotaExceededError("limit"), "B": series("B", (NOV27, "1"))})
        twelve = FakeSource({"C": series("C", (NOV27, "2"))})
        specs = [
            spec("A", PROVIDER_EODHD),
            spec("B", PROVIDER_EODHD),
            spec("C", PROVIDER_TWELVE_DATA),
        ]
        result = collect_series(
            specs, {PROVIDER_EODHD: eodhd, PROVIDER_TWELVE_DATA: twelve}, START, END, tmp_path
        )
        assert eodhd.calls == ["A"]  # B was skipped, not requested
        assert "skipped" in result.failures["B"]
        assert "C" in result.series

    def test_synthetic_instruments_are_never_fetched(self, tmp_path: Path) -> None:
        source = FakeSource({})
        result = collect_series(
            [spec("FAAAZ26", PROVIDER_SYNTHETIC)], {PROVIDER_EODHD: source}, START, END, tmp_path
        )
        assert result.series == {}
        assert source.calls == []


class TestAsOf:
    def test_it_is_the_latest_day_every_instrument_has(self) -> None:
        a = series("A", (NOV26, "1"), (NOV30, "1"))
        b = series("B", (NOV26, "1"), (NOV27, "1"))
        assert common_as_of([a, b]) == NOV27

    def test_empty_inputs_are_rejected(self) -> None:
        with pytest.raises(SnapshotError, match="no series"):
            common_as_of([])
        with pytest.raises(SnapshotError, match="no closes"):
            common_as_of([PriceSeries("E", ())])


class TestAssemble:
    def specs(self) -> tuple[InstrumentSpec, ...]:
        return (
            spec("US1", PROVIDER_TWELVE_DATA, country="US"),
            spec(
                "LON",
                PROVIDER_EODHD,
                currency="GBP",
                price_unit=MINOR,
                country="GB",
                exchange="LSE",
                provider_symbol="LON.LSE",
            ),
            spec(
                "FUS1Z26",
                PROVIDER_SYNTHETIC,
                kind="future",
                currency="PLN",
                underlying="US1",
                exchange="GPW",
            ),
        )

    def data(self) -> dict[str, PriceSeries]:
        return {
            "US1": series("US1", (NOV26, "100"), (NOV27, "101"), currency="USD"),
            "LON": series("LON", (NOV26, "3600"), (NOV27, "3643"), (NOV30, "3700")),
        }

    def test_clips_to_the_common_date_and_derives_futures(self) -> None:
        snap = assemble_snapshot(self.specs(), self.data(), {"USD": {NOV27: D("4.1")}})
        assert snap.as_of == NOV27
        assert date(2026, 11, 30) not in snap.instrument("LON").closes
        future = snap.instrument("FUS1Z26")
        assert future.synthetic is True
        assert future.underlying == "US1"
        assert future.multiplier == D(10)
        assert future.expiry == date(2026, 12, 18)
        assert future.close_on(NOV27) > snap.instrument("US1").close_on(NOV27)

    def test_pence_unit_and_exchange_are_carried_over(self) -> None:
        snap = assemble_snapshot(self.specs(), self.data(), {"GBP": {NOV27: D("5.3")}})
        london = snap.instrument("LON")
        assert (london.currency, london.price_unit, london.exchange) == ("GBP", "minor", "LSE")
        assert snap.instrument("US1").exchange is None  # US spec leaves it to the provider

    def test_provider_exchange_fills_a_missing_exchange(self) -> None:
        data = self.data()
        data["US1"] = PriceSeries("US1", data["US1"].closes, currency="USD", exchange="NASDAQ")
        snap = assemble_snapshot(self.specs(), data, {"USD": {NOV27: D("4.1")}})
        assert snap.instrument("US1").exchange == "NASDAQ"

    def test_a_currency_mismatch_is_an_error(self) -> None:
        data = self.data()
        data["US1"] = series("US1", (NOV27, "1"), currency="EUR")
        with pytest.raises(SnapshotError, match="US1: provider says EUR, expected USD"):
            assemble_snapshot(self.specs(), data, {"USD": {NOV27: D("4.1")}})

    def test_fx_after_the_as_of_date_is_dropped(self) -> None:
        snap = assemble_snapshot(
            self.specs(), self.data(), {"USD": {NOV27: D("4.1"), NOV30: D("4.2")}}
        )
        assert NOV30 not in snap.fx["USD"]


class TestBuild:
    def test_failures_are_reported_together_and_nothing_is_built(self, tmp_path: Path) -> None:
        sources = {
            PROVIDER_EODHD: FakeSource({"A": NotFoundError("gone"), "B": ProviderError("x")})
        }
        specs = (spec("A", PROVIDER_EODHD), spec("B", PROVIDER_EODHD))
        with pytest.raises(SnapshotError, match=r"2 instrument\(s\) missing.*A: .*B: .*cached"):
            build_snapshot(specs, sources, FakeFx(), START, END, tmp_path)

    def test_builds_a_snapshot_with_fx_for_every_currency(self, tmp_path: Path) -> None:
        sources = {
            PROVIDER_TWELVE_DATA: FakeSource({"A": series("A", (NOV27, "5"), currency="USD")})
        }
        snap = build_snapshot(
            (spec("A", PROVIDER_TWELVE_DATA),), sources, FakeFx(), START, END, tmp_path
        )
        assert set(snap.fx) == {"USD", "EUR", "GBP"}
        assert snap.fx_rate("EUR", NOV27) == D("4.1")
