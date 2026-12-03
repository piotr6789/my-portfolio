"""The instruments of the demo dataset: well-known public tickers, chosen to cover every market
and price unit the app must handle. They are examples, not anyone's holdings.

Futures prices have no free source, so they are generated from the underlying stock (marked
synthetic). Contract specifications below are assumptions for the demo and unverified.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

PROVIDER_TWELVE_DATA = "twelvedata"
PROVIDER_EODHD = "eodhd"
PROVIDER_SYNTHETIC = "synthetic"

MAJOR = "major"  # quoted in the currency itself
MINOR = "minor"  # quoted in 1/100 of the currency (London pence, GBX)

FUTURE_EXPIRY = date(2026, 12, 18)  # third Friday of December 2026 (assumed series expiry)
FUTURE_MULTIPLIER = Decimal(10)  # shares per contract (assumption, unverified)
FUTURE_TICK_SIZE = Decimal("0.01")  # assumption, unverified


@dataclass(frozen=True)
class InstrumentSpec:
    symbol: str  # our display symbol
    name: str
    kind: str  # "stock" | "etf" | "future"
    country: str
    currency: str  # trading currency (GBP for London, quoted in pence)
    price_unit: str
    provider: str
    provider_symbol: str
    exchange: str | None = None  # None: taken from the provider response
    underlying: str | None = None  # futures only
    sleeve: str | None = None  # "crypto" for crypto-related listings; otherwise by kind


def _us(symbol: str, name: str, kind: str = "stock") -> InstrumentSpec:
    return InstrumentSpec(symbol, name, kind, "US", "USD", MAJOR, PROVIDER_TWELVE_DATA, symbol)


def _eodhd(
    symbol: str,
    name: str,
    kind: str,
    country: str,
    suffix: str,
    currency: str,
    exchange: str,
    unit: str = MAJOR,
) -> InstrumentSpec:
    return InstrumentSpec(
        symbol, name, kind, country, currency, unit, PROVIDER_EODHD, f"{symbol}.{suffix}", exchange
    )


US_ETFS = (
    _us("SPY", "SPDR S&P 500 ETF Trust", "etf"),
    _us("QQQ", "Invesco QQQ Trust", "etf"),
    _us("VTI", "Vanguard Total Stock Market ETF", "etf"),
    _us("VGK", "Vanguard FTSE Europe ETF", "etf"),
    _us("EEM", "iShares MSCI Emerging Markets ETF", "etf"),
    _us("BND", "Vanguard Total Bond Market ETF", "etf"),
)
UCITS_ETFS = (
    _eodhd("VWCE", "Vanguard FTSE All-World UCITS ETF (Acc)", "etf", "IE", "XETRA", "EUR", "XETRA"),
    _eodhd("SXR8", "iShares Core S&P 500 UCITS ETF (Acc)", "etf", "IE", "XETRA", "EUR", "XETRA"),
)
US_STOCKS = (
    _us("AAPL", "Apple"),
    _us("MSFT", "Microsoft"),
    _us("NVDA", "NVIDIA"),
    _us("AMZN", "Amazon.com"),
    _us("KO", "Coca-Cola"),
    _us("JPM", "JPMorgan Chase"),
    _us("XOM", "Exxon Mobil"),
    _us("JNJ", "Johnson & Johnson"),
)


def _crypto(symbol: str, name: str, kind: str = "stock") -> InstrumentSpec:
    return InstrumentSpec(
        symbol, name, kind, "US", "USD", MAJOR, PROVIDER_TWELVE_DATA, symbol, sleeve="crypto"
    )


# Listed crypto exposure: companies and ETFs traded on regular exchanges (no coins, no wallets).
CRYPTO_STOCKS = (
    _crypto("MSTR", "Strategy (MicroStrategy)"),
    _crypto("MARA", "MARA Holdings (Marathon Digital)"),
    _crypto("COIN", "Coinbase Global"),
    _crypto("CRCL", "Circle Internet Group"),
    _crypto("RIOT", "Riot Platforms"),
)
CRYPTO_ETFS = (
    _crypto("IBIT", "iShares Bitcoin Trust ETF", "etf"),
    _crypto("FBTC", "Fidelity Wise Origin Bitcoin Fund", "etf"),
    _crypto("ETHA", "iShares Ethereum Trust ETF", "etf"),
)
GPW_STOCKS = tuple(
    _eodhd(symbol, name, "stock", "PL", "WAR", "PLN", "GPW")
    for symbol, name in (
        ("PKO", "PKO Bank Polski"),
        ("PZU", "PZU"),
        ("KGH", "KGHM Polska Miedź"),
        ("PEO", "Bank Pekao"),
        ("CDR", "CD Projekt"),
        ("LPP", "LPP"),
        ("DNP", "Dino Polska"),
        ("ALE", "Allegro.eu"),
    )
)
EUROPE_STOCKS = (
    _eodhd("ASML", "ASML Holding", "stock", "NL", "AS", "EUR", "Euronext Amsterdam"),
    _eodhd("SAP", "SAP", "stock", "DE", "XETRA", "EUR", "XETRA"),
    _eodhd("MC", "LVMH", "stock", "FR", "PA", "EUR", "Euronext Paris"),
    _eodhd("SHEL", "Shell", "stock", "GB", "LSE", "GBP", "LSE", MINOR),
    _eodhd("AZN", "AstraZeneca", "stock", "GB", "LSE", "GBP", "LSE", MINOR),
)


def _future(stock: InstrumentSpec) -> InstrumentSpec:
    return InstrumentSpec(
        symbol=f"F{stock.symbol}Z26",  # GPW-style series: F + underlying + month letter + year
        name=f"{stock.name} future Dec 2026",
        kind="future",
        country="PL",
        currency="PLN",
        price_unit=MAJOR,
        provider=PROVIDER_SYNTHETIC,
        provider_symbol=stock.symbol,
        exchange="GPW",
        underlying=stock.symbol,
    )


GPW_FUTURES = tuple(_future(stock) for stock in GPW_STOCKS)

UNIVERSE: tuple[InstrumentSpec, ...] = (
    US_ETFS
    + UCITS_ETFS
    + US_STOCKS
    + CRYPTO_STOCKS
    + CRYPTO_ETFS
    + GPW_STOCKS
    + EUROPE_STOCKS
    + GPW_FUTURES
)
FX_CURRENCIES = ("USD", "EUR", "GBP")  # NBP table A, rates are PLN per unit
