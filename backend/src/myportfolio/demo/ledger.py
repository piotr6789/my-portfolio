"""Deterministic synthetic ledger for the demo: five accounts, two years of trades, dividends and
futures, built on the committed market snapshot.

Everything here is *invented* (dates, lots, prices relative to the snapshot, fee levels, tax rates)
so the UI and the calculation engine can be built against a realistic multi-currency, multi-account
history before any real data exists. Assumptions are marked and unverified (see docs/03).
"""

import math
from dataclasses import dataclass, replace
from datetime import date
from decimal import ROUND_DOWN, ROUND_HALF_UP, ROUND_UP, Decimal

from myportfolio.demo.snapshot import Snapshot
from myportfolio.domain.ledger import (
    Account,
    AccountKind,
    AnyEntry,
    Buy,
    Deposit,
    Dividend,
    FutureTrade,
    FxConversion,
    Sell,
)
from myportfolio.domain.money import Currency, Money
from myportfolio.domain.price_units import PriceUnit, to_major

PLN, EUR, USD = Currency.PLN, Currency.EUR, Currency.USD
CENT = Decimal("0.01")

ACCOUNTS = (
    Account("ike", "IKE", "xtb", AccountKind.IKE, PLN),
    Account("pln", "Konto PLN", "xtb", AccountKind.TAXABLE, PLN),
    Account("eur", "Konto EUR", "xtb", AccountKind.TAXABLE, EUR),
    Account("usd", "Konto USD", "xtb", AccountKind.TAXABLE, USD),
    Account("futures", "Konto kontraktów", "other", AccountKind.FUTURES, PLN),
)
_ACCOUNT = {a.id: a for a in ACCOUNTS}

# Demo assumptions (unverified): commission 0.1% with a minimum, FX spread 0.5%, futures 4 PLN each.
COMMISSION_RATE = Decimal("0.001")
MIN_COMMISSION = {
    PLN: Decimal("5"),
    EUR: Decimal("1"),
    USD: Decimal("1"),
    Currency.GBP: Decimal("1"),
}
FX_FEE_RATE = Decimal("0.005")
FUTURE_COMMISSION_PLN = Decimal("4")
DEPOSIT_STEP = Decimal(500)

# Yearly IKE contribution limits in PLN (unverified: confirm with an official source in Phase 3).
IKE_YEARLY_LIMIT_PLN = {2025: Decimal("26019"), 2026: Decimal("28260")}

# Withholding tax at source by country of the issuer (demo assumptions, unverified).
WITHHOLDING_PERCENT = {"US": "15", "NL": "15", "DE": "26.375", "GB": "0", "PL": "19", "FR": "25"}

# (symbol, day, price factor vs the snapshot close, approximate PLN amount)
Lot = tuple[str, str, str, int]
BUYS: dict[str, tuple[Lot, ...]] = {
    "ike": (
        ("VWCE", "2025-03-10", "0.88", 7000),
        ("VWCE", "2025-09-15", "0.95", 6000),
        ("VWCE", "2026-04-14", "0.97", 6000),
        ("SXR8", "2025-05-12", "0.86", 4000),
        ("SXR8", "2026-02-09", "0.96", 5000),
        ("PKO", "2025-04-07", "0.80", 2000),
        ("PKO", "2026-01-12", "0.92", 2000),
        ("PZU", "2025-06-02", "0.90", 1500),
        ("PZU", "2026-03-02", "0.98", 1500),
        ("KGH", "2025-07-14", "0.85", 1200),
        ("KGH", "2026-05-04", "1.03", 1200),
        ("PEO", "2025-08-11", "0.93", 1500),
    ),
    "pln": (
        ("CDR", "2025-02-17", "0.78", 4200),
        ("CDR", "2026-03-16", "0.95", 2800),
        ("LPP", "2025-05-26", "0.88", 3500),
        ("DNP", "2025-10-06", "0.92", 3200),
        ("ALE", "2026-01-26", "0.85", 2400),
        ("SHEL", "2025-09-01", "0.97", 4200),
        ("AZN", "2026-02-23", "0.94", 3800),
    ),
    "eur": (
        ("ASML", "2025-04-22", "0.82", 6300),
        ("ASML", "2026-01-19", "0.95", 4900),
        ("SAP", "2025-11-10", "1.05", 4200),
        ("MC", "2026-06-08", "1.02", 3500),
    ),
    "usd": (
        ("SPY", "2025-02-24", "0.83", 28800),
        ("SPY", "2025-12-01", "0.96", 19200),
        ("QQQ", "2025-03-31", "0.85", 21600),
        ("VTI", "2025-06-23", "0.90", 16800),
        ("VGK", "2025-11-03", "0.97", 10800),
        ("EEM", "2026-02-02", "0.99", 9600),
        ("BND", "2025-08-04", "0.99", 8400),
        ("AAPL", "2025-04-14", "0.78", 4200),
        ("AAPL", "2026-05-18", "0.99", 2800),
        ("MSFT", "2025-07-07", "0.85", 4600),
        ("NVDA", "2025-05-05", "0.55", 3200),
        ("NVDA", "2026-02-16", "0.90", 2400),
        ("AMZN", "2025-09-22", "0.96", 3500),
        ("KO", "2025-10-20", "0.99", 2100),
        ("JPM", "2025-12-15", "1.00", 2900),
        ("XOM", "2026-03-23", "1.02", 2200),
        ("JNJ", "2026-04-27", "1.04", 2100),
        # crypto-related listings (the Crypto sleeve)
        ("IBIT", "2025-08-11", "0.92", 7500),
        ("IBIT", "2026-03-09", "0.88", 4500),
        ("FBTC", "2025-11-24", "0.85", 3000),
        ("ETHA", "2026-01-19", "0.80", 3200),
        ("MSTR", "2025-09-08", "1.55", 3800),
        ("MSTR", "2026-06-15", "1.10", 2200),
        ("MARA", "2025-10-13", "1.35", 2400),
        ("COIN", "2026-02-23", "1.25", 3000),
        ("CRCL", "2025-12-08", "1.40", 2600),
        ("RIOT", "2026-04-20", "1.15", 1800),
    ),
}
# (symbol, account, day, fraction of the held quantity sold, price factor)
SELLS = (
    ("AAPL", "usd", "2026-06-12", "0.35", "1.12"),
    ("XOM", "usd", "2026-08-10", "0.40", "0.97"),
    ("MARA", "usd", "2026-08-17", "0.50", "0.95"),
)
# (symbol, account, pay day, dividend per share as % of the snapshot close)
DIVIDENDS = (
    ("KO", "usd", "2025-12-15", "0.75"),
    ("KO", "usd", "2026-04-01", "0.75"),
    ("KO", "usd", "2026-07-01", "0.75"),
    ("KO", "usd", "2026-10-01", "0.75"),
    ("JNJ", "usd", "2026-06-09", "0.80"),
    ("JNJ", "usd", "2026-09-08", "0.80"),
    ("XOM", "usd", "2026-06-10", "0.90"),
    ("XOM", "usd", "2026-09-10", "0.90"),
    ("JPM", "usd", "2026-01-30", "0.65"),
    ("JPM", "usd", "2026-04-30", "0.65"),
    ("JPM", "usd", "2026-07-31", "0.65"),
    ("JPM", "usd", "2026-10-30", "0.65"),
    ("MSFT", "usd", "2025-12-11", "0.20"),
    ("MSFT", "usd", "2026-03-12", "0.20"),
    ("MSFT", "usd", "2026-06-11", "0.20"),
    ("MSFT", "usd", "2026-09-10", "0.20"),
    ("AAPL", "usd", "2026-02-12", "0.12"),
    ("AAPL", "usd", "2026-05-14", "0.12"),
    ("PKO", "ike", "2026-06-20", "5.00"),
    ("PZU", "ike", "2026-07-10", "6.00"),
    ("PEO", "ike", "2026-06-12", "7.00"),
    ("SAP", "eur", "2026-05-28", "1.10"),
    ("ASML", "eur", "2026-01-28", "0.25"),
    ("ASML", "eur", "2026-04-29", "0.25"),
    ("ASML", "eur", "2026-07-29", "0.25"),
    ("ASML", "eur", "2026-10-28", "0.25"),
    ("SHEL", "pln", "2025-12-20", "0.90"),
    ("SHEL", "pln", "2026-03-27", "0.90"),
    ("SHEL", "pln", "2026-06-26", "0.90"),
    ("SHEL", "pln", "2026-09-25", "0.90"),
    ("AZN", "pln", "2026-05-15", "0.60"),
)
# (future, day, contracts, price factor)
FUTURE_OPENS = (
    ("FPKOZ26", "2026-09-21", 3, "0.99"),
    ("FPZUZ26", "2026-09-21", 2, "1.00"),
    ("FKGHZ26", "2026-09-28", 1, "0.98"),
    ("FPEOZ26", "2026-10-05", 3, "1.01"),
    ("FCDRZ26", "2026-10-12", 2, "0.97"),
    ("FLPPZ26", "2026-10-19", 1, "1.00"),
    ("FDNPZ26", "2026-10-26", 1, "0.99"),
    ("FALEZ26", "2026-11-02", 4, "1.02"),
)
FUTURES_FUNDING = ("2026-09-01", Decimal(25000))


@dataclass(frozen=True)
class DemoLedger:
    accounts: tuple[Account, ...]
    entries: tuple[AnyEntry, ...]  # chronological, with unique natural keys
    snapshot: Snapshot


def demo_fx_rate(snapshot: Snapshot, currency: str, day: date) -> Decimal:
    """PLN per unit of ``currency`` on ``day``. Real NBP rates inside the snapshot window; before
    it, a smooth synthetic wave around the as-of rate (a demo stand-in for NBP history)."""
    if currency == "PLN":
        return Decimal(1)
    rates = snapshot.fx[currency]
    if day >= min(rates):
        return snapshot.fx_rate(currency, day)
    base = snapshot.fx_rate(currency, snapshot.as_of)
    days = (snapshot.as_of - day).days
    wave = Decimal(str(round(0.035 * math.sin(days / 58.0), 6)))
    return (base * (1 + wave)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)


def _round_up(value: Decimal, step: Decimal = CENT) -> Decimal:
    return (value / step).to_integral_value(rounding=ROUND_UP) * step


def _major_close(snapshot: Snapshot, symbol: str) -> Decimal:
    instrument = snapshot.instrument(symbol)
    unit = PriceUnit.MINOR if instrument.price_unit == "minor" else PriceUnit.MAJOR
    return to_major(instrument.close_on(snapshot.as_of), unit)


def _commission(gross: Decimal, currency: Currency) -> Decimal:
    value = (gross * COMMISSION_RATE).quantize(CENT, rounding=ROUND_HALF_UP)
    return max(value, MIN_COMMISSION[currency])


@dataclass(frozen=True, order=True)
class _Event:
    day: date
    order: int  # buys, sells and futures before dividends on the same day
    kind: str
    payload: tuple[str, ...]


def _events() -> list[_Event]:
    events = [
        _Event(date.fromisoformat(day), 0, "buy", (account, symbol, factor, str(pln)))
        for account, lots in BUYS.items()
        for symbol, day, factor, pln in lots
    ]
    events += [
        _Event(date.fromisoformat(day), 1, "sell", (account, symbol, fraction, factor))
        for symbol, account, day, fraction, factor in SELLS
    ]
    events += [
        _Event(date.fromisoformat(day), 1, "future", ("futures", symbol, str(contracts), factor))
        for symbol, day, contracts, factor in FUTURE_OPENS
    ]
    events += [
        _Event(date.fromisoformat(day), 2, "dividend", (account, symbol, percent))
        for symbol, account, day, percent in DIVIDENDS
    ]
    return sorted(events)


class _Builder:
    """Replays the plan chronologically, topping up cash (deposits, FX conversions) as needed."""

    def __init__(self, snapshot: Snapshot) -> None:
        self.snapshot = snapshot
        self.entries: list[AnyEntry] = []
        self.cash: dict[tuple[str, Currency], Decimal] = {}
        self.held: dict[tuple[str, str], Decimal] = {}

    # -- helpers ---------------------------------------------------------------------------
    def _add(self, entry: AnyEntry, *effects: tuple[Currency, Decimal]) -> None:
        self.entries.append(entry)
        for currency, amount in effects:
            key = (entry.account_id, currency)
            self.cash[key] = self.cash.get(key, Decimal(0)) + amount

    def _key(self) -> str:
        return f"demo-{len(self.entries) + 1:04d}"

    def _price(self, symbol: str, factor: str) -> Decimal:
        return (_major_close(self.snapshot, symbol) * Decimal(factor)).quantize(CENT)

    def _deposit(self, account_id: str, day: date, currency: Currency, shortfall: Decimal) -> None:
        amount = _round_up(shortfall, DEPOSIT_STEP)
        entry = Deposit(account_id, day, self._key(), Money(amount, currency))
        self._add(entry, (currency, amount))

    def _ensure_cash(self, account_id: str, day: date, currency: Currency, need: Decimal) -> None:
        have = self.cash.get((account_id, currency), Decimal(0))
        if have >= need:
            return
        account = _ACCOUNT[account_id]
        if currency == account.currency:
            self._deposit(account_id, day, currency, need - have)
            return
        if account.currency != PLN:
            raise ValueError("the demo only converts from a PLN account")
        shortfall = need - have
        rate = demo_fx_rate(self.snapshot, currency.value, day)
        sold = _round_up(shortfall * rate / (1 - FX_FEE_RATE))
        while True:
            fee = _round_up(sold * FX_FEE_RATE)
            bought = ((sold - fee) / rate).quantize(CENT, rounding=ROUND_DOWN)
            if bought >= shortfall:
                break
            sold += CENT
        self._ensure_cash(account_id, day, PLN, sold)
        conversion = FxConversion(
            account_id, day, self._key(), Money(sold, PLN), Money(bought, currency), Money(fee, PLN)
        )
        self._add(conversion, (PLN, -sold), (currency, bought))

    # -- plan steps ------------------------------------------------------------------------
    def fund_futures(self) -> None:
        day, amount = FUTURES_FUNDING
        entry = Deposit("futures", date.fromisoformat(day), "demo-funding", Money(amount, PLN))
        self._add(entry, (PLN, amount))

    def buy(self, day: date, account_id: str, symbol: str, factor: str, pln: str) -> None:
        currency = Currency(self.snapshot.instrument(symbol).currency)
        price = self._price(symbol, factor)
        pln_price = price * demo_fx_rate(self.snapshot, currency.value, day)
        shares = (Decimal(pln) / pln_price).to_integral_value(rounding=ROUND_DOWN)
        quantity = max(Decimal(1), shares)
        commission = _commission(quantity * price, currency)
        cost = quantity * price + commission
        self._ensure_cash(account_id, day, currency, cost)
        trade = Buy(
            account_id,
            day,
            self._key(),
            symbol,
            quantity,
            price,
            currency,
            Money(commission, currency),
        )
        self._add(trade, (currency, -cost))
        self.held[(account_id, symbol)] = self.held.get((account_id, symbol), Decimal(0)) + quantity

    def sell(self, day: date, account_id: str, symbol: str, fraction: str, factor: str) -> None:
        currency = Currency(self.snapshot.instrument(symbol).currency)
        owned = self.held[(account_id, symbol)]
        quantity = (owned * Decimal(fraction)).to_integral_value(rounding=ROUND_DOWN)
        price = self._price(symbol, factor)
        commission = _commission(quantity * price, currency)
        trade = Sell(
            account_id,
            day,
            self._key(),
            symbol,
            quantity,
            price,
            currency,
            Money(commission, currency),
        )
        self._add(trade, (currency, quantity * price - commission))
        self.held[(account_id, symbol)] = owned - quantity

    def dividend(self, day: date, account_id: str, symbol: str, percent: str) -> None:
        instrument = self.snapshot.instrument(symbol)
        currency = Currency(instrument.currency)
        close = _major_close(self.snapshot, symbol)
        per_share = (close * Decimal(percent) / 100).quantize(CENT, rounding=ROUND_HALF_UP)
        gross = (self.held.get((account_id, symbol), Decimal(0)) * per_share).quantize(CENT)
        if gross <= 0:
            return
        ike_polish = _ACCOUNT[account_id].kind is AccountKind.IKE and instrument.country == "PL"
        rate = Decimal(0) if ike_polish else Decimal(WITHHOLDING_PERCENT[instrument.country])
        tax = (gross * rate / 100).quantize(CENT, rounding=ROUND_HALF_UP)
        entry = Dividend(
            account_id, day, self._key(), symbol, Money(gross, currency), Money(tax, currency)
        )
        self._add(entry, (currency, gross - tax))

    def open_future(self, day: date, symbol: str, contracts: str, factor: str) -> None:
        instrument = self.snapshot.instrument(symbol)
        price = (instrument.close_on(self.snapshot.as_of) * Decimal(factor)).quantize(CENT)
        count = int(contracts)
        commission = FUTURE_COMMISSION_PLN * count
        self._ensure_cash("futures", day, PLN, commission)
        trade = FutureTrade(
            "futures",
            day,
            self._key(),
            symbol,
            "open",
            count,
            price,
            instrument.multiplier or Decimal(1),
            PLN,
            Money(commission, PLN),
        )
        self._add(trade, (PLN, -commission))


def build_demo_ledger(snapshot: Snapshot) -> DemoLedger:
    builder = _Builder(snapshot)
    builder.fund_futures()
    for event in _events():
        if event.kind == "buy":
            builder.buy(event.day, *event.payload)
        elif event.kind == "sell":
            builder.sell(event.day, *event.payload)
        elif event.kind == "dividend":
            builder.dividend(event.day, *event.payload)
        else:
            builder.open_future(event.day, event.payload[1], event.payload[2], event.payload[3])
    chronological = sorted(builder.entries, key=lambda e: e.on)  # stable within a day
    entries = tuple(replace(e, key=f"demo-{n:04d}") for n, e in enumerate(chronological, 1))
    return DemoLedger(ACCOUNTS, entries, snapshot)
