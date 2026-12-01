"""A plain-data summary of the demo ledger (used by the API and the command line)."""

from decimal import Decimal

from myportfolio.demo.ledger import DemoLedger
from myportfolio.domain.ledger import cash_balances, positions


def _text(amount: Decimal) -> str:
    return f"{amount:.2f}"


def summarize(ledger: DemoLedger) -> dict[str, object]:
    cash = cash_balances(ledger.entries)
    held = positions(ledger.entries)
    accounts = []
    for account in ledger.accounts:
        accounts.append(
            {
                "id": account.id,
                "name": account.name,
                "kind": account.kind.value,
                "currency": account.currency.value,
                "entries": sum(1 for e in ledger.entries if e.account_id == account.id),
                "positions": sum(1 for (account_id, _) in held if account_id == account.id),
                "cash": {
                    currency.value: _text(amount)
                    for (account_id, currency), amount in sorted(
                        cash.items(), key=lambda item: item[0][1].value
                    )
                    if account_id == account.id and amount != 0
                },
            }
        )
    return {
        "as_of": ledger.snapshot.as_of.isoformat(),
        "instruments": len(ledger.snapshot.instruments),
        "entries": len(ledger.entries),
        "first_entry": min(e.on for e in ledger.entries).isoformat(),
        "last_entry": max(e.on for e in ledger.entries).isoformat(),
        "accounts": accounts,
    }
