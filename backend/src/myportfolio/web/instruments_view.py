"""The Instrumenty screen: how each instrument is classified and which provider symbol feeds it."""

from collections.abc import Mapping
from dataclasses import dataclass

from myportfolio.demo.snapshot import Snapshot
from myportfolio.domain.portfolio import Sleeve, default_sleeve

KIND_LABELS = {"etf": "ETF", "stock": "Akcja", "future": "Kontrakt"}
SLEEVE_LABELS = {
    "core": "Core",
    "satellite": "Satellite",
    "crypto": "Crypto",
    "contracts": "Kontrakty",
}
SOURCE_LABELS = {"twelvedata": "Twelve Data", "eodhd": "EODHD", "synthetic": "wyliczony (demo)"}


@dataclass(frozen=True)
class InstrumentRow:
    symbol: str
    name: str
    kind: str
    sleeve: str
    currency: str
    unit: str
    exchange: str
    provider_symbol: str
    source: str
    sleeve_key: str = ""
    base_sleeve_key: str = ""  # Core or Satellite: what the select shows when Crypto is unticked
    crypto: bool = False
    fixed_sleeve: bool = False  # futures cannot leave Contracts


def _base_sleeve(chosen: Sleeve | None, kind: str) -> str:
    """The sleeve the select shows: the chosen one, or the default of the kind for crypto."""
    if chosen is None or chosen is Sleeve.CRYPTO:
        return default_sleeve(kind).value
    return chosen.value


def instrument_rows(
    snapshot: Snapshot, sleeves: Mapping[str, Sleeve] | None = None
) -> tuple[InstrumentRow, ...]:
    sleeves = sleeves or {}
    rows = [
        InstrumentRow(
            symbol=i.symbol,
            name=i.name,
            kind=KIND_LABELS[i.kind],
            sleeve=SLEEVE_LABELS[(sleeves.get(i.symbol) or default_sleeve(i.kind)).value],
            currency=i.currency,
            unit="grosze (GBX)" if i.price_unit == "minor" else "waluta główna",
            exchange=i.exchange or "—",
            provider_symbol=i.provider_symbol,
            source=SOURCE_LABELS[i.provider],
            sleeve_key=(sleeves.get(i.symbol) or default_sleeve(i.kind)).value,
            base_sleeve_key=_base_sleeve(sleeves.get(i.symbol), i.kind),
            crypto=sleeves.get(i.symbol) is Sleeve.CRYPTO,
            fixed_sleeve=i.kind == "future",
        )
        for i in snapshot.instruments
    ]
    order = {"Core": 0, "Satellite": 1, "Crypto": 2, "Kontrakty": 3}
    return tuple(sorted(rows, key=lambda r: (order[r.sleeve], r.symbol)))
