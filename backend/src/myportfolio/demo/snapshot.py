"""Demo market snapshot: the committed JSON file, its model, and the synthetic futures pricing."""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from pydantic import BaseModel, Field, field_validator, model_validator

DEFAULT_SNAPSHOT_PATH = Path(__file__).parent / "snapshot.json"
SNAPSHOT_NOTE = (
    "Demo data. Prices come from Twelve Data and EODHD (end of day); FX from NBP; futures are "
    "synthetic (derived from the underlying). Not for redistribution or trading."
)


def future_price(
    spot: Decimal, day: date, expiry: date, annual_rate: Decimal = Decimal("0.05")
) -> Decimal:
    """Cost-of-carry price: spot grown at ``annual_rate`` until expiry (never below spot)."""
    days = max((expiry - day).days, 0)
    price = spot * (1 + annual_rate * Decimal(days) / Decimal(365))
    return price.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class DemoInstrument(BaseModel):
    symbol: str
    name: str
    kind: str
    country: str
    exchange: str | None
    currency: str
    price_unit: str
    provider: str
    provider_symbol: str
    synthetic: bool
    closes: dict[date, Decimal]  # may be empty for instruments that are no longer held
    underlying: str | None = None
    multiplier: Decimal | None = None
    tick_size: Decimal | None = None
    expiry: date | None = None
    sleeve: str | None = (
        None  # a hint where the owner would put it (e.g. "crypto"); default by kind
    )

    @field_validator("closes")
    @classmethod
    def _closes_positive(cls, closes: dict[date, Decimal]) -> dict[date, Decimal]:
        if any(price <= 0 for price in closes.values()):
            raise ValueError("closing prices must be positive")
        return closes

    def close_on(self, day: date) -> Decimal:
        return self.closes[day]


class Snapshot(BaseModel):
    as_of: date
    generated_at: str
    note: str
    fx: dict[str, dict[date, Decimal]]
    instruments: list[DemoInstrument]
    # Real data only, never part of the committed demo file. ``complete`` is False there because a
    # sold instrument (or one whose quote failed today) has no close on the as-of date.
    complete: bool = Field(default=True, exclude=True)
    live_fx: dict[str, tuple[date, Decimal]] = Field(default_factory=dict, exclude=True)

    @model_validator(mode="after")
    def _consistent(self) -> "Snapshot":
        symbols = [i.symbol for i in self.instruments]
        if len(symbols) != len(set(symbols)):
            raise ValueError("duplicate instrument symbols")
        # an instrument with no closes at all (e.g. long sold) is priced from its trades instead
        missing = [i.symbol for i in self.instruments if i.closes and self.as_of not in i.closes]
        if self.complete and missing:
            raise ValueError(f"no close on the as-of date for: {', '.join(missing)}")
        for currency, rates in self.fx.items():
            if not any(day <= self.as_of for day in rates):
                raise ValueError(f"no {currency} rate on or before the as-of date")
        return self

    def instrument(self, symbol: str) -> DemoInstrument:
        return next(i for i in self.instruments if i.symbol == symbol)

    def fx_rate(self, currency: str, day: date) -> Decimal:
        """PLN per unit: the last published NBP rate on or before ``day`` (PLN itself is 1)."""
        if currency == "PLN":
            return Decimal(1)
        rates = self.fx[currency]
        eligible = [d for d in rates if d <= day]
        if not eligible:
            raise KeyError(f"no {currency} rate on or before {day}")
        return rates[max(eligible)]


def load_snapshot(path: Path = DEFAULT_SNAPSHOT_PATH) -> Snapshot:
    return Snapshot.model_validate_json(path.read_text(encoding="utf-8"))


def dump_snapshot(snapshot: Snapshot, path: Path) -> None:
    path.write_text(snapshot.model_dump_json(indent=1) + "\n", encoding="utf-8")
