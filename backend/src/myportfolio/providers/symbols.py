"""Where to look an XTB ticker up: which provider and under which symbol.

XTB tickers carry a market suffix (``AAA.US``). The suffix decides the provider and the provider's
own symbol. The owner can override the symbol per instrument on the Instrumenty screen, so this is
only the starting guess (``unverified`` until a lookup succeeds)."""

from dataclasses import dataclass

PROVIDER_TWELVE_DATA = "twelvedata"
PROVIDER_EODHD = "eodhd"
PROVIDER_MANUAL = "manual"  # no automatic source: the price stays at the last trade price


@dataclass(frozen=True)
class Listing:
    provider: str
    provider_symbol: str
    country: str
    exchange: str


# suffix -> (provider, provider exchange code, country, exchange name)
_MARKETS = {
    "US": (PROVIDER_TWELVE_DATA, "", "US", "US"),
    "PL": (PROVIDER_EODHD, "WAR", "PL", "GPW"),
    "DE": (PROVIDER_EODHD, "XETRA", "DE", "XETRA"),
    "NL": (PROVIDER_EODHD, "AS", "NL", "Euronext Amsterdam"),
    "UK": (PROVIDER_EODHD, "LSE", "GB", "LSE"),
}


def listing_for(ticker: str) -> Listing:
    base, _, suffix = ticker.rpartition(".")
    market = _MARKETS.get(suffix)
    if market is None or not base:
        return Listing(PROVIDER_MANUAL, "", "", "")
    provider, code, country, exchange = market
    symbol = base if not code else f"{base}.{code}"
    return Listing(provider, symbol, country, exchange)
