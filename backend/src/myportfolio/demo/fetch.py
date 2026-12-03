"""Builds the demo snapshot from the market data providers.

I/O lives behind small protocols so the logic is testable with fakes. Responses are cached on disk
(untracked) because EODHD bills failed calls and allows only 20 per day: a re-run after a failure
never repeats a call that already answered.
"""

import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Protocol

from myportfolio.demo.snapshot import (
    SNAPSHOT_NOTE,
    DemoInstrument,
    Snapshot,
    future_price,
)
from myportfolio.demo.universe import (
    FUTURE_EXPIRY,
    FUTURE_MULTIPLIER,
    FUTURE_TICK_SIZE,
    FX_CURRENCIES,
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


class SnapshotError(Exception):
    """The snapshot cannot be built (missing instruments, currency mismatch, ...)."""


class DailyCloseSource(Protocol):
    def daily_closes(self, symbol: str, start: date, end: date) -> PriceSeries: ...


class FxSource(Protocol):
    def rates(self, currency: str, start: date, end: date) -> dict[date, Decimal]: ...


@dataclass
class Collected:
    series: dict[str, PriceSeries] = field(default_factory=dict)
    failures: dict[str, str] = field(default_factory=dict)


def _cache_file(cache_dir: Path, provider: str, symbol: str, start: date, end: date) -> Path:
    return cache_dir / provider / f"{symbol.replace('/', '_')}_{start}_{end}.json"


def _read_cache(path: Path) -> PriceSeries | str | None:
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    if "error" in data:
        return str(data["error"])
    closes = tuple(
        DailyClose(date.fromisoformat(day), Decimal(price)) for day, price in data["closes"].items()
    )
    return PriceSeries(data["symbol"], closes, data.get("currency"), data.get("exchange"))


def _write_cache(path: Path, value: PriceSeries | str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(value, str):
        payload: dict[str, object] = {"error": value}
    else:
        payload = {
            "symbol": value.symbol,
            "currency": value.currency,
            "exchange": value.exchange,
            "closes": {c.day.isoformat(): str(c.close) for c in value.closes},
        }
    path.write_text(json.dumps(payload), encoding="utf-8")


def collect_series(
    specs: Iterable[InstrumentSpec],
    sources: dict[str, DailyCloseSource],
    start: date,
    end: date,
    cache_dir: Path,
    log: Callable[[str], None] = lambda _: None,
) -> Collected:
    """Fetch (or read from cache) the daily closes of every non-synthetic instrument."""
    result = Collected()
    exhausted: set[str] = set()
    for spec in specs:
        if spec.provider == PROVIDER_SYNTHETIC:
            continue
        path = _cache_file(cache_dir, spec.provider, spec.provider_symbol, start, end)
        cached = _read_cache(path)
        if isinstance(cached, PriceSeries):
            result.series[spec.symbol] = cached
            log(f"cache  {spec.symbol}")
            continue
        if isinstance(cached, str):
            result.failures[spec.symbol] = f"{cached} (cached)"
            continue
        if spec.provider in exhausted:
            result.failures[spec.symbol] = "skipped: provider quota exhausted"
            continue
        try:
            series = sources[spec.provider].daily_closes(spec.provider_symbol, start, end)
        except NotFoundError as error:
            _write_cache(path, "not found")
            result.failures[spec.symbol] = str(error)
        except QuotaExceededError as error:
            exhausted.add(spec.provider)
            result.failures[spec.symbol] = str(error)
        except ProviderError as error:
            result.failures[spec.symbol] = str(error)  # not cached: may be transient
        else:
            _write_cache(path, series)
            result.series[spec.symbol] = series
            log(f"fetched {spec.symbol}")
    return result


def common_as_of(series: Iterable[PriceSeries]) -> date:
    """The latest day for which every instrument has a close."""
    lasts = []
    for s in series:
        last = s.last()
        if last is None:
            raise SnapshotError(f"{s.symbol} has no closes")
        lasts.append(last.day)
    if not lasts:
        raise SnapshotError("no series to build a snapshot from")
    return min(lasts)


def assemble_snapshot(
    specs: tuple[InstrumentSpec, ...],
    series: dict[str, PriceSeries],
    fx: dict[str, dict[date, Decimal]],
    generated_at: datetime | None = None,
) -> Snapshot:
    as_of = common_as_of(series.values())
    instruments: list[DemoInstrument] = []
    for spec in specs:
        if spec.provider == PROVIDER_SYNTHETIC:
            continue
        data = series[spec.symbol]
        if data.currency and data.currency != spec.currency:
            raise SnapshotError(
                f"{spec.symbol}: provider says {data.currency}, expected {spec.currency}"
            )
        closes = {c.day: c.close for c in data.closes if c.day <= as_of}
        instruments.append(
            DemoInstrument(
                symbol=spec.symbol,
                name=spec.name,
                kind=spec.kind,
                country=spec.country,
                exchange=spec.exchange or data.exchange,
                currency=spec.currency,
                price_unit=spec.price_unit,
                provider=spec.provider,
                provider_symbol=spec.provider_symbol,
                synthetic=False,
                closes=closes,
                sleeve=spec.sleeve,
            )
        )
    by_symbol = {i.symbol: i for i in instruments}
    for spec in specs:
        if spec.provider != PROVIDER_SYNTHETIC:
            continue
        underlying = by_symbol[spec.underlying or ""]
        instruments.append(
            DemoInstrument(
                symbol=spec.symbol,
                name=spec.name,
                kind="future",
                country=spec.country,
                exchange=spec.exchange,
                currency=spec.currency,
                price_unit=spec.price_unit,
                provider=PROVIDER_SYNTHETIC,
                provider_symbol=spec.provider_symbol,
                synthetic=True,
                closes={d: future_price(p, d, FUTURE_EXPIRY) for d, p in underlying.closes.items()},
                underlying=underlying.symbol,
                multiplier=FUTURE_MULTIPLIER,
                tick_size=FUTURE_TICK_SIZE,
                expiry=FUTURE_EXPIRY,
            )
        )
    stamp = (generated_at or datetime.now(UTC)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return Snapshot(
        as_of=as_of,
        generated_at=stamp,
        note=SNAPSHOT_NOTE,
        fx={c: {d: r for d, r in rates.items() if d <= as_of} for c, rates in fx.items()},
        instruments=instruments,
    )


def build_snapshot(
    specs: tuple[InstrumentSpec, ...],
    sources: dict[str, DailyCloseSource],
    fx_source: FxSource,
    start: date,
    end: date,
    cache_dir: Path,
    log: Callable[[str], None] = lambda _: None,
) -> Snapshot:
    collected = collect_series(specs, sources, start, end, cache_dir, log)
    if collected.failures:
        lines = "; ".join(f"{symbol}: {why}" for symbol, why in collected.failures.items())
        raise SnapshotError(
            f"{len(collected.failures)} instrument(s) missing ({lines}). Successful responses are "
            "cached: fix the cause (or wait for the quota to reset) and run again."
        )
    fx = {code: fx_source.rates(code, start, end) for code in FX_CURRENCIES}
    return assemble_snapshot(specs, collected.series, fx)


__all__ = [
    "PROVIDER_EODHD",
    "PROVIDER_TWELVE_DATA",
    "Collected",
    "SnapshotError",
    "assemble_snapshot",
    "build_snapshot",
    "collect_series",
    "common_as_of",
]
