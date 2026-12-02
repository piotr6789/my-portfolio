"""Content of the Ustawienia (settings) screen. Never contains a secret value: only whether a key
is configured."""

from dataclasses import dataclass
from decimal import Decimal

from myportfolio.config import Settings
from myportfolio.demo.ledger import (
    COMMISSION_RATE,
    FUTURE_COMMISSION_PLN,
    FX_FEE_RATE,
    IKE_YEARLY_LIMIT_PLN,
    WITHHOLDING_PERCENT,
)
from myportfolio.domain.portfolio import DEFAULT_MARGIN_RATE

NBSP = "\N{NO-BREAK SPACE}"


@dataclass(frozen=True)
class SourceStatus:
    name: str
    purpose: str
    configured: bool | None  # None: needs no key


@dataclass(frozen=True)
class Assumption:
    label: str
    value: str
    where: str


def data_sources(settings: Settings) -> tuple[SourceStatus, ...]:
    return (
        SourceStatus(
            "Twelve Data", "ceny akcji i ETF-ów z USA", settings.twelve_data_api_key is not None
        ),
        SourceStatus("EODHD", "ceny z GPW, Europy i Londynu", settings.eodhd_api_key is not None),
        SourceStatus("NBP", "oficjalne kursy walut", None),
    )


def _percent(value: Decimal) -> str:
    return f"{(value * 100).normalize():f}%".replace(".", ",")


def _amount(value: Decimal) -> str:
    return f"{int(value):,}".replace(",", NBSP) + f"{NBSP}zł"


def assumptions() -> tuple[Assumption, ...]:
    """Everything the numbers rest on that is not taken from data: all unverified."""
    limits = ", ".join(f"{year}: {_amount(limit)}" for year, limit in IKE_YEARLY_LIMIT_PLN.items())
    withholding = ", ".join(
        f"{country} {rate.replace('.', ',')}%" for country, rate in WITHHOLDING_PERCENT.items()
    )
    margin = _percent(DEFAULT_MARGIN_RATE) + " ekspozycji"
    commission = _percent(COMMISSION_RATE) + " wartości, z minimum"
    per_contract = f"{FUTURE_COMMISSION_PLN}{NBSP}zł".replace(".", ",")
    return (
        Assumption("Depozyt zabezpieczający kontraktów", margin, "silnik"),
        Assumption("Prowizja od transakcji", commission, "dane demo"),
        Assumption("Spread przy przewalutowaniu", _percent(FX_FEE_RATE), "dane demo"),
        Assumption("Prowizja za kontrakt", per_contract, "dane demo"),
        Assumption("Roczne limity wpłat na IKE", limits, "ustawienie"),
        Assumption("Podatek u źródła od dywidend", withholding, "dane demo"),
    )
