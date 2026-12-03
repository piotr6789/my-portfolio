"""Cross-checks between the three sheets of one statement.

The sheets describe the same history three ways, so they must agree. A disagreement is never
fixed silently: it becomes an :class:`Issue` (a missing purchase, or a quantity change the cash
operations do not explain, typically a split or a transfer between brokers).
"""

from collections import defaultdict
from decimal import Decimal

from myportfolio.importers.xtb.parser import Issue, ParsedExport


def reconcile(export: ParsedExport) -> list[Issue]:
    issues: list[Issue] = []
    opened: dict[str, Decimal] = defaultdict(Decimal)
    sold: dict[str, Decimal] = defaultdict(Decimal)
    for op in export.cash:
        if op.trade is None or op.position_id is None:
            continue
        target = opened if op.trade.side == "open" else sold
        target[op.position_id] += op.trade.quantity

    closed_volume: dict[str, Decimal] = defaultdict(Decimal)
    first_row: dict[str, int] = {}
    ticker_of: dict[str, str] = {}
    for position in export.closed:
        closed_volume[position.position_id] += position.volume
        first_row.setdefault(position.position_id, position.row)
        ticker_of[position.position_id] = position.ticker

    unexplained_open: dict[str, Decimal] = defaultdict(Decimal)
    for position_id, volume in closed_volume.items():
        ticker = ticker_of[position_id]
        if position_id not in opened:
            issues.append(
                Issue(
                    "Closed Positions",
                    first_row[position_id],
                    f"{ticker}: the purchase of position {position_id} is missing from Cash "
                    "Operations; it can be rebuilt from Closed Positions",
                )
            )
            unexplained_open[ticker] += volume
        if sold.get(position_id, Decimal(0)) != volume:
            issues.append(
                Issue(
                    "Closed Positions",
                    first_row[position_id],
                    f"{ticker}: position {position_id} closed {volume} in Closed Positions "
                    f"but Cash Operations sold {sold.get(position_id, Decimal(0))}",
                )
            )

    implied: dict[str, Decimal] = defaultdict(Decimal)
    for op in export.cash:
        if op.trade is not None:
            sign = 1 if op.trade.side == "open" else -1
            implied[op.ticker] += sign * op.trade.quantity
    for ticker, quantity in unexplained_open.items():
        implied[ticker] += quantity

    reported: dict[str, Decimal] = defaultdict(Decimal)
    rows: dict[str, int] = {}
    for held in export.open:
        reported[held.ticker] += held.volume
        rows.setdefault(held.ticker, held.row)
    for ticker in sorted(set(implied) | set(reported)):
        difference = reported.get(ticker, Decimal(0)) - implied.get(ticker, Decimal(0))
        if difference != 0:
            issues.append(
                Issue(
                    "Open Positions",
                    rows.get(ticker, 0),
                    f"{ticker}: Open Positions has {difference.normalize():+f} more than the "
                    "operations explain (a split or a transfer from another broker?)",
                )
            )
    return issues
