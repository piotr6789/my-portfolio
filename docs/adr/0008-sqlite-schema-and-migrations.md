# ADR-0008: SQLite schema, text decimals and code-driven migrations

Status: accepted

## Context
The ledger is the source of truth (docs/02-domain-model.md); positions, cost basis and returns are
derived by replaying it. The app needs a local, single-file store that preserves money exactly and can
evolve without losing the owner's data.

## Decision
- **No position tables.** Stored: accounts, instruments, an immutable ledger, price points, FX rates,
  sleeve targets and a small `meta` table.
- **Decimals are stored as text** (`DecimalText`): SQLite would otherwise coerce them to REAL (binary
  float). Binding a `float` is rejected. Ledger entry payloads are JSON with decimals as strings.
- **Idempotent imports** through a unique natural key per ledger entry; existing keys are skipped, never
  overwritten.
- **Alembic migrations run from code** (`migrate(engine)`) on the connection we pass in, with batch mode
  for SQLite. A test fails if the models drift from the migrations. Migrations never import app types.
- Foreign keys on and WAL journal mode for every connection.

## Consequences
Numeric SQL (SUM, ORDER BY on amounts) is not available on text columns; aggregation is done in the
domain layer, which is where the rules live anyway. Targets and instrument edits can now be persisted.
