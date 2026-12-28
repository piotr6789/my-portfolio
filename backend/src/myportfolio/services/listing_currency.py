"""What currency a London listing is really quoted in.

The XTB ticker suffix does not say: ``.UK`` covers ETFs in dollars and shares in pence, and reading
pence as dollars inflates a holding about a hundred times. The quote provider names the currency, so
it is asked once per instrument (only the ticker leaves the machine). When it differs from what
the import assumed, the NBP rates are stored and the statements are read again, which corrects the
trades already in the ledger."""

from datetime import date, timedelta
from pathlib import Path

from sqlalchemy import Engine, func, select

from myportfolio.db.market import load_listings, store_fx, store_listing
from myportfolio.db.models import InstrumentRow, LedgerEntryRow, MetaRow
from myportfolio.db.session import session_scope
from myportfolio.demo.fetch import DailyCloseSource, FxSource
from myportfolio.providers.base import ProviderError, QuotaExceededError
from myportfolio.providers.yahoo import yahoo_symbol
from myportfolio.services.importing import import_directory
from myportfolio.services.market_refresh import fetch_fx_rates

AMBIGUOUS_EXCHANGES = ("LSE",)
# the provider's spelling -> (currency, price unit)
QUOTATIONS = {
    "GBp": ("GBP", "minor"),
    "GBP": ("GBP", "major"),
    "USD": ("USD", "major"),
    "EUR": ("EUR", "major"),
}
LOOKBACK_DAYS = 14
RATE_MARGIN_DAYS = 10


def confirm_listings(
    engine: Engine,
    quotes: DailyCloseSource,
    fx_source: FxSource,
    statements: Path,
    today: date,
) -> tuple[str, ...]:
    """Confirm every listing not confirmed yet. Returns the instruments whose currency or unit
    turned out to be different. A failed lookup is simply tried again next time."""
    with session_scope(engine) as session:
        known = load_listings(session)
        waiting = [
            (row.symbol, name, (row.currency, row.price_unit))
            for row in session.scalars(select(InstrumentRow).order_by(InstrumentRow.symbol))
            if row.exchange in AMBIGUOUS_EXCHANGES
            and row.symbol not in known
            and (name := yahoo_symbol(row.provider, row.provider_symbol))
        ]
        first_entry = session.scalar(select(func.min(LedgerEntryRow.occurred_on)))
    changed: list[str] = []
    for symbol, name, assumed in waiting:
        try:
            series = quotes.daily_closes(name, today - timedelta(days=LOOKBACK_DAYS), today)
            found = QUOTATIONS.get(series.currency or "")
            if found is None:
                continue
            currency = found[0]
            rates = {}
            if found != assumed and first_entry is not None:
                # before anything is changed: a currency without rates cannot be valued
                start = first_entry - timedelta(days=RATE_MARGIN_DAYS)
                rates = fetch_fx_rates(fx_source, currency, start, today)
        except QuotaExceededError:
            break
        except ProviderError:
            continue
        with session_scope(engine) as session:
            store_fx(session, currency, rates)
            store_listing(session, symbol, *found)
            if found != assumed:
                # history rejected while the unit was wrong is worth fetching again
                for key in (f"yahoo:{symbol}", f"yahoo_tried:{symbol}"):
                    if row := session.get(MetaRow, key):
                        session.delete(row)
                changed.append(symbol)
    if changed:
        import_directory(engine, statements)
    return tuple(changed)
