"""Turn a parsed XTB statement into ledger entries for one account.

Decisions (docs/05-xtb-import.md): the cash ``Amount`` of a trade is authoritative. When the
instrument is quoted in another currency than the account, XTB converts inside the trade row, so
an explicit :class:`FxConversion` (no separate fee: the spread is inside the rate) precedes the
trade. A missing purchase is rebuilt from Closed Positions and a split is inferred from the open
quantity, both with an issue so the owner sees them.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from itertools import pairwise
from pathlib import Path

from myportfolio.domain.ledger import (
    Account,
    AccountKind,
    AnyEntry,
    Buy,
    Deposit,
    Dividend,
    Fee,
    FxConversion,
    Interest,
    Receipt,
    Sell,
    StockSplit,
    Withdrawal,
    cash_effects,
    positions,
)
from myportfolio.domain.money import Currency, Money
from myportfolio.importers.xtb.parser import CashOperation, Issue, ParsedExport

CENT = Decimal("0.01")
NEGATIVE_CASH_TOLERANCE = Decimal(1)  # in the account currency: XTB rounds and books late
# Quotation currency by ticker suffix. ``UK`` is only a first guess (USD, verified for London ETFs):
# London also quotes in pence, which the statement does not say. The quote provider does, and the
# confirmed currency is then passed in as ``currencies`` (services/listing_currency.py).
SUFFIX_CURRENCY = {
    "PL": Currency.PLN,
    "US": Currency.USD,
    "DE": Currency.EUR,
    "NL": Currency.EUR,
    "UK": Currency.USD,
}
KIND_OF_CATEGORY = {"STOCK": "stock", "ETF": "etf", "ETC": "etf", "ETN": "etf"}
SPLIT_FACTORS = (2, 3, 4, 5, 8, 10, 20)
_ACCOUNT_BY_PREFIX = {
    "PLN": ("pln", "Konto PLN", AccountKind.TAXABLE, Currency.PLN),
    "EUR": ("eur", "Konto EUR", AccountKind.TAXABLE, Currency.EUR),
    "USD": ("usd", "Konto USD", AccountKind.TAXABLE, Currency.USD),
    "IKE": ("ike", "IKE", AccountKind.IKE, Currency.PLN),
    "IKZE": ("ikze", "IKZE", AccountKind.IKZE, Currency.PLN),
}


@dataclass(frozen=True)
class SeenInstrument:
    ticker: str
    name: str
    kind: str
    currency: Currency
    category: str


@dataclass(frozen=True)
class MappedStatement:
    account: Account
    entries: tuple[AnyEntry, ...]
    instruments: dict[str, SeenInstrument]
    issues: tuple[Issue, ...]


def account_for_file(path: Path) -> Account:
    """The account follows from the file name prefix (``PLN_...``, ``IKE_...``), so the account
    number never has to be stored or shown."""
    prefix = path.name.split("_", 1)[0].upper()
    if prefix not in _ACCOUNT_BY_PREFIX:
        raise ValueError(f"cannot tell the account from the file name {path.name!r}")
    account_id, name, kind, currency = _ACCOUNT_BY_PREFIX[prefix]
    return Account(account_id, name, "xtb", kind, currency)


def instrument_currency(
    ticker: str, currencies: Mapping[str, Currency] | None = None
) -> Currency | None:
    if currencies and ticker in currencies:
        return currencies[ticker]
    return SUFFIX_CURRENCY.get(ticker.rsplit(".", 1)[-1])


def map_statement(
    export: ParsedExport, account: Account, currencies: Mapping[str, Currency] | None = None
) -> MappedStatement:
    issues: list[Issue] = list(export.issues)
    entries: list[tuple[CashOperation | None, AnyEntry]] = []
    instruments: dict[str, SeenInstrument] = {}
    ordered = _cancel_corrections(sorted(export.cash, key=lambda op: (op.time, op.id)), issues)
    withholding = _withholding_by_dividend(ordered)
    used_tax: set[str] = set()

    def key(op: CashOperation, suffix: str = "") -> str:
        return f"{account.id}:{op.id}{suffix}"

    for op in ordered:
        day = op.time.date()
        money = Money(abs(op.amount), account.currency)
        if op.amount == 0:
            continue
        match op.type:
            case "Deposit" | "IKE deposit" | "Transfer":
                kind = Deposit if op.amount > 0 else Withdrawal
                entries.append((op, kind(account.id, day, key(op), money, _between_accounts(op))))
            case "Withdrawal":
                kind = Withdrawal if op.amount < 0 else Deposit
                entries.append((op, kind(account.id, day, key(op), money)))
            case "Stock purchase" | "Stock sell":
                mapped = _map_trade(op, account, instruments, issues, currencies)
                entries.extend((op, e) for e in mapped)
            case "Dividend":
                tax = withholding.get(op.id)
                if tax is not None:
                    used_tax.add(tax.id)
                tax_money = Money(abs(tax.amount) if tax else Decimal(0), account.currency)
                entries.append(
                    (op, Dividend(account.id, day, key(op), op.ticker, money, tax_money))
                )
                _see(op, account, instruments, issues, currencies)
            case "Withholding tax":
                pass  # attached to its dividend (or reported below)
            case "SEC fee" | "Free funds interest tax":
                description = "SEC fee" if op.type == "SEC fee" else "Interest tax"
                kind_fee = Fee(
                    account.id, day, key(op), money, f"{description} {op.ticker}".strip()
                )
                entries.append((op, kind_fee if op.amount < 0 else _refund(op, account, key(op))))
            case "Free funds interest":
                entry: AnyEntry = (
                    Interest(account.id, day, key(op), money)
                    if op.amount > 0
                    else Fee(account.id, day, key(op), money, "Negative interest")
                )
                entries.append((op, entry))
            case _:
                pass  # already reported as an issue by the parser

    for op in ordered:
        if op.type == "Withholding tax" and op.id not in used_tax:
            issues.append(
                Issue("Cash Operations", op.row, f"{op.ticker}: withholding tax without a dividend")
            )
            money = Money(abs(op.amount), account.currency)
            entries.append(
                (
                    op,
                    Fee(
                        account.id,
                        op.time.date(),
                        f"{account.id}:{op.id}",
                        money,
                        "Withholding tax",
                    ),
                )
            )

    rebuilt = _rebuild_missing_purchases(export, account, ordered, instruments, issues, currencies)
    final = [entry for _, entry in entries] + rebuilt
    final.sort(key=lambda e: e.on)  # stable: the time order within a day is kept
    final = _insert_splits(final, export, account, issues)
    _check_soundness(final, account, issues)
    return MappedStatement(account, tuple(final), instruments, tuple(issues))


_CORRECTION = re.compile(r"^corr .* from (\d{4}-\d{2}-\d{2})$")


def _cancel_corrections(ordered: list[CashOperation], issues: list[Issue]) -> list[CashOperation]:
    """A ``corr ... from <day>`` row reverses an earlier dividend or tax row of the same ticker:
    both are dropped, so the ledger looks as if the original had never been booked. A correction
    with no original stays as an adjustment and is reported."""
    cancelled: set[str] = set()
    for op in ordered:
        match = _CORRECTION.match(op.comment)
        if match is None or op.type not in ("Dividend", "Withholding tax"):
            continue
        origin = date.fromisoformat(match[1])
        original = next(
            (
                other
                for other in ordered
                if other.id not in cancelled
                and other.type == op.type
                and other.ticker == op.ticker
                and other.amount == -op.amount
                and other.time.date() == origin
                and not other.comment.startswith("corr ")
            ),
            None,
        )
        if original is None:
            issues.append(
                Issue("Cash Operations", op.row, f"{op.ticker}: a correction has no original row")
            )
            continue
        cancelled.update((op.id, original.id))
    return [op for op in ordered if op.id not in cancelled]


def _refund(op: CashOperation, account: Account, key: str) -> AnyEntry:
    return Interest(account.id, op.time.date(), key, Money(abs(op.amount), account.currency))


def _withholding_by_dividend(ordered: list[CashOperation]) -> dict[str, CashOperation]:
    """Pair every dividend with the withholding-tax row of the same ticker and day."""
    taxes: dict[tuple[str, date], list[CashOperation]] = {}
    for op in ordered:
        if op.type == "Withholding tax":
            taxes.setdefault((op.ticker, op.time.date()), []).append(op)
    paired: dict[str, CashOperation] = {}
    for op in ordered:
        if op.type == "Dividend":
            candidates = taxes.get((op.ticker, op.time.date()), [])
            if candidates:
                paired[op.id] = candidates.pop(0)
    return paired


def _see(
    op: CashOperation,
    account: Account,
    instruments: dict[str, SeenInstrument],
    issues: list[Issue],
    currencies: Mapping[str, Currency] | None,
) -> Currency | None:
    currency = instrument_currency(op.ticker, currencies)
    if currency is None:
        if op.ticker and op.ticker not in instruments:
            issues.append(
                Issue(
                    "Cash Operations", op.row, f"{op.ticker}: unknown quotation currency (suffix)"
                )
            )
        return None
    kind = KIND_OF_CATEGORY.get(op.category)
    if kind is None and op.ticker not in instruments:
        issues.append(
            Issue("Cash Operations", op.row, f"{op.ticker}: unknown category {op.category!r}")
        )
    instruments.setdefault(
        op.ticker,
        SeenInstrument(
            op.ticker, op.instrument or op.ticker, kind or "stock", currency, op.category
        ),
    )
    return currency


def _between_accounts(op: CashOperation) -> bool:
    """XTB books a move between two accounts of one client as a "Transfer" (with a currency
    exchange) or, into IKE, as an "IKE deposit" whose comment says so on both sides."""
    comment = op.comment.lower()
    return op.type == "Transfer" or comment.startswith(
        ("transfer in operation", "transfer out operation")
    )


def _map_trade(
    op: CashOperation,
    account: Account,
    instruments: dict[str, SeenInstrument],
    issues: list[Issue],
    currencies: Mapping[str, Currency] | None,
) -> list[AnyEntry]:
    currency = _see(op, account, instruments, issues, currencies)
    if currency is None or op.trade is None:
        return []
    day, buying = op.time.date(), op.type == "Stock purchase"
    gross = (op.trade.quantity * op.trade.price).quantize(Decimal("0.0000001"))
    cash = abs(op.amount)
    result: list[AnyEntry] = []
    commission = Decimal(0)
    if currency is account.currency:
        extra = (cash - gross) if buying else (gross - cash)
        commission = extra.quantize(CENT) if extra > CENT else Decimal(0)
    elif buying:
        # converted first: the foreign cash it creates pays for the purchase
        result.append(
            FxConversion(
                account.id,
                day,
                f"{account.id}:{op.id}:fx",
                Money(cash, account.currency),
                Money(gross, currency),
                Money(Decimal(0), account.currency),
            )
        )
    trade = Buy if buying else Sell
    result.append(
        trade(
            account.id,
            day,
            f"{account.id}:{op.id}",
            op.ticker,
            op.trade.quantity,
            op.trade.price,
            currency,
            Money(commission, currency),
        )
    )
    if not buying and currency is not account.currency:
        # converted after the sale: the proceeds in foreign cash are what gets exchanged
        result.append(
            FxConversion(
                account.id,
                day,
                f"{account.id}:{op.id}:fx",
                Money(gross, currency),
                Money(cash, account.currency),
                Money(Decimal(0), currency),
            )
        )
    return result


def _rebuild_missing_purchases(
    export: ParsedExport,
    account: Account,
    ordered: list[CashOperation],
    instruments: dict[str, SeenInstrument],
    issues: list[Issue],
    currencies: Mapping[str, Currency] | None,
) -> list[AnyEntry]:
    opened = {op.position_id for op in ordered if op.trade and op.trade.side == "open"}
    rebuilt: list[AnyEntry] = []
    seen: set[str] = set()
    for closed in export.closed:
        if closed.position_id in opened or closed.position_id in seen:
            continue
        seen.add(closed.position_id)
        currency = instrument_currency(closed.ticker, currencies)
        volume = sum(
            (c.volume for c in export.closed if c.position_id == closed.position_id), Decimal(0)
        )
        if currency is not account.currency:
            issues.append(
                Issue(
                    "Closed Positions",
                    closed.row,
                    f"{closed.ticker}: purchase of position {closed.position_id} cannot be "
                    "rebuilt (needs a currency conversion)",
                )
            )
            continue
        instruments.setdefault(
            closed.ticker,
            SeenInstrument(
                closed.ticker,
                closed.instrument,
                KIND_OF_CATEGORY.get(closed.category, "stock"),
                currency,
                closed.category,
            ),
        )
        rebuilt.append(
            Receipt(
                account.id,
                closed.open_time.date(),
                f"{account.id}:pos:{closed.position_id}:open",
                closed.ticker,
                volume,
                closed.open_price,
                currency,
                Money(Decimal(0), currency),
            )
        )
    return rebuilt


def _insert_splits(
    entries: list[AnyEntry], export: ParsedExport, account: Account, issues: list[Issue]
) -> list[AnyEntry]:
    reported: dict[str, Decimal] = {}
    for position in export.open:
        reported[position.ticker] = reported.get(position.ticker, Decimal(0)) + position.volume
    try:
        held = {symbol: qty for (_, symbol), qty in positions(entries).items()}
    except ValueError:
        return entries  # a short position is reported by the soundness check; no guessing on top
    result = list(entries)
    for ticker, volume in sorted(reported.items()):
        difference = volume - held.get(ticker, Decimal(0))
        found = _find_split(result, ticker, difference) if difference > 0 else None
        if found is None:
            continue  # the reconciliation already reported any unexplained quantity
        index, factor = found
        day = result[index].on
        split_key = f"{account.id}:split:{ticker}:{day}"
        result.insert(index, StockSplit(account.id, day, split_key, ticker, factor))
        issues.append(
            Issue(
                "Open Positions",
                0,
                f"{ticker}: a {factor}:1 split was inferred on {day} from the open quantity "
                "and the price jump; please confirm it",
            )
        )
    return result


def _find_split(
    entries: list[AnyEntry], ticker: str, difference: Decimal
) -> tuple[int, Decimal] | None:
    """The first gap between two trades where a clean split factor explains ``difference``."""
    trades = [
        (i, e) for i, e in enumerate(entries) if isinstance(e, Buy | Sell) and e.symbol == ticker
    ]
    held = Decimal(0)
    for (_, previous), (index, following) in pairwise(trades):
        held += previous.quantity if isinstance(previous, Buy) else -previous.quantity
        factor = _factor_for(held, difference, previous.price, following.price)
        if factor is not None:
            return index, factor
    return None


def _factor_for(
    held: Decimal, difference: Decimal, before: Decimal, after: Decimal
) -> Decimal | None:
    """A split factor ``k`` explains ``difference`` when ``held * (k - 1) == difference`` and the
    price fell to about ``1/k`` between the two surrounding trades."""
    if held <= 0:
        return None
    for k in SPLIT_FACTORS:
        if held * (k - 1) == difference and abs(after * k / before - 1) < Decimal("0.35"):
            return Decimal(k)
    return None


def _check_soundness(entries: list[AnyEntry], account: Account, issues: list[Issue]) -> None:
    """Cash must not be clearly negative at the end of a day (a deposit can be booked a moment
    after the purchase it pays for) and no position may go short."""
    balances: dict[Currency, Decimal] = {}
    for index, entry in enumerate(entries):
        for effect in cash_effects(entry):
            balances[effect.currency] = balances.get(effect.currency, Decimal(0)) + effect.amount
        last_of_day = index + 1 == len(entries) or entries[index + 1].on != entry.on
        if last_of_day:
            for currency, balance in balances.items():
                if balance < -NEGATIVE_CASH_TOLERANCE:
                    issues.append(
                        Issue(
                            "Cash Operations",
                            0,
                            f"cash is negative ({balance:.2f} {currency}) at the end of {entry.on}",
                        )
                    )
                    return
    try:
        positions(entries)
    except ValueError as error:
        issues.append(Issue("Cash Operations", 0, str(error)))
