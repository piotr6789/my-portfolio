# 06 — IBKR import (future)

**Status: not started.** The owner plans to add IBKR later; today only XTB is held.

## Design obligations now (so IBKR is cheap later)

- Importers implement one interface: `Importer.parse(file) -> ImportResult`
  (`entries: list[LedgerEntry]`, `issues: list[ImportIssue]`).
- `Account.broker` already distinguishes `xtb` / `ibkr`.
- Ledger entry types are broker-neutral (`02-domain-model.md` §5).
- No broker-specific logic in `domain/`.

## Options to evaluate when we get there

1. **Flex Query / Activity Statement export (CSV/XML)** — consistent with the
   export-based approach; no credentials stored. Preferred default.
2. **Official IBKR connector / API** (prices via snapshot) — would give live prices for
   IBKR holdings; needs credentials/session handling; decide in an ADR.

## To document then

- Export format, trade IDs, multi-currency cash handling, commissions, dividends and
  withholding rows, corporate actions, account types (IKE not applicable at IBKR).
