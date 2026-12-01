# 00 — Vision and requirements

## Vision

One place that answers, accurately and in PLN: *what do I own, what is it worth,
what did it cost me (including fees and FX), what did it return, and how is it
split between my long-term core and my speculative satellite.*

Inspiration: myfund.pl. Difference: self-hosted, data stays local, built around
the owner's real accounts (XTB IKE / PLN / EUR / USD, IBKR later).

## Context (from the planning conversation)

- Owner holds positions only at XTB today; IBKR is planned.
- Accounts: **IKE**, regular **PLN** account, **EUR** account, **USD** account.
- Instruments held now: Nasdaq and NYSE stocks, plus BESI (Euronext Amsterdam, EUR)
  and Rolls-Royce (LSE, GBX pence). GPW (Warsaw, PLN) stocks expected later.
- Contracts are **GPW futures** (e.g. FTPEZ26, FPKN26, FOPLZ26), not CFDs.
- Development order: UI + engine on demo data first, real data connected last (ADR-0005).
- Positions are added/removed by **importing XTB exports**, not by an API
  (XTB has no usable public API; an unofficial MCP server exists but is not trusted).
- Live quotes are **end-of-day / delayed**, which is sufficient (long-term portfolio).

## Functional requirements

### FR-1 Import
- Import XTB exports (Cash Operations, Closed Positions, Open Positions) per account.
- Idempotent re-import; unrecognized rows flagged, never dropped.
- IBKR import later via the same importer interface.
- Manual correction of instrument mapping (symbol, sleeve, price unit).

### FR-2 Portfolio views
- Consolidated portfolio (all accounts, in PLN) and per-account.
- Sleeve split: Core / Satellite / Contracts, with weights and (optional) target drift.
- Per position: quantity, avg cost (PLN + native), price + as-of date, value, P/L
  (instrument vs FX), weight, fees paid.
- Cash balances per account/currency included in the totals.

### FR-3 Calculations (see `03-calculations.md`)
- Cost basis in PLN at NBP rate of the transaction date; FX effect separated.
- Commissions and conversion fees tracked and netted.
- XIRR (money-weighted) and TWR; absolute gain; realized vs unrealized.
- Dividends: gross, withholding tax, net; dividend history.
- IKE: no capital-gains tax modelling inside IKE; track contribution against yearly limit.
- Taxable accounts: FIFO PIT-38 estimate, clearly labelled as an estimate.

### FR-4 Prices & FX
- NBP table A FX rates (USD, EUR, GBP, …) cached locally.
- Prices from a swappable provider chain with per-position "price as of" date;
  manual price override; fallback to price from the last Open Positions export.

### FR-5 Charts
- Portfolio value over time, allocation by sleeve / currency / country / asset class,
  contribution history, dividends over time.

### FR-6 Platforms
- Web app first. Mobile later (see `07-ui-and-mobile.md`).

## Non-functional requirements

- **Correctness over speed**: money math fully tested (see `08-testing-strategy.md`).
- **Local-first & private**: Docker on owner's machine; no cloud, no telemetry.
- **Reproducible**: DB is rebuildable from raw imports (keep raw files + import log).
- **Clean UI**: minimal, readable, dark/light, Polish locale formatting (1 234,56 zł).
- **Maintainable**: strict typing, layered architecture, ADRs, docs kept current.

## Non-goals (for now)

- Order execution / trading.
- Real-time streaming quotes.
- Multi-user / auth beyond optional local password.
- Official tax filing (only an estimate for self-control).
- Storing broker credentials.
