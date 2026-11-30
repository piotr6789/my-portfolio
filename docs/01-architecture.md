# 01 — Architecture

## Overview

```
 XTB/IBKR export files ──► importers ──► domain events ──► db (SQLite)
                                                              │
 NBP FX ─┐                                                    ▼
 prices ─┴─► providers ──► db cache ──► services ──► api (JSON) / web (HTML+HTMX)
                                          ▲
                                       domain (pure calculations)
```

Single deployable: one FastAPI process serving JSON API and HTML pages, one SQLite
file, one Docker container (`docker compose up`).

## Layers and rules

| Layer | Responsibility | May import |
|---|---|---|
| `domain` | Value objects, entities, calculations (cost basis, FIFO, XIRR, TWR, tax estimate) | stdlib only |
| `importers` | Parse broker files into normalized `domain` events; report unknown rows | `domain` |
| `providers` | NBP FX, price sources behind `Protocol`s | `domain`, httpx |
| `db` | ORM models, repositories, migrations | `domain` |
| `services` | Use-cases: import file, refresh prices, build portfolio snapshot | all above |
| `api` / `web` | HTTP only; thin; no business logic | `services` |

Enforce `domain` purity in review and (later) with an import-linter test.

## Key design choices

- **Event-sourced-ish ledger**: the DB stores normalized, immutable *ledger entries*
  (buy, sell, deposit, withdrawal, dividend, tax, fee, FX conversion, interest,
  corporate action). Positions, cost basis and returns are **derived** by replaying
  the ledger. This makes recalculation after a bug fix trivial.
- **Raw import retention**: each imported file is stored (hash + metadata) under
  `data/imports/`; every ledger entry references its source file and row.
- **Idempotency**: natural key per entry (broker, account, broker-transaction-id,
  or a deterministic hash of the row) with a unique constraint.
- **Provider interface**: `PriceProvider.get_prices(symbols) -> list[PricePoint]`,
  `FxProvider.get_rate(currency, date)`. Providers return explicit `price_unit`
  (e.g. GBX) and `as_of` date.
- **Time**: store UTC timestamps plus the broker-local date where tax rules care
  about the calendar day.
- **Config**: pydantic-settings from env / `.env`; paths default to `./data`.
- **Auth**: none by default (localhost). Optional single password later if the port
  is ever exposed on the LAN.

## Deployment

- `Dockerfile` (multi-stage, non-root, uv-based), `docker-compose.yml` with a volume
  `./data:/app/data` and port `8000`.
- DB migrations run on container start (`alembic upgrade head`).
- Backups: the whole `data/` dir; document a one-line backup command in the README
  once it exists.

## Mobile strategy hook

The JSON API under `/api` is the contract for any future mobile client; web pages
use the same services. See `07-ui-and-mobile.md`.
