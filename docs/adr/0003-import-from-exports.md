# ADR-0003: Positions come from broker export imports

- Status: accepted (2026-11-30)

## Context
XTB has no usable official API (reported shut down in 2025; unofficial MCP servers
require credentials and are untrusted). IBKR offers official options but the owner
currently holds only XTB.

## Decision
- Ledger is built by importing broker export files (XTB now, IBKR later).
- No broker credentials are stored by the app.
- Imports are idempotent and retain the raw file; unknown rows surface as issues.
- Importers sit behind one interface so IBKR is an addition, not a rewrite.

## Consequences
Valuation depends on a separate price source (ADR-0004). Export format drift is a
maintenance risk, mitigated by fixtures and clear issue reporting.
