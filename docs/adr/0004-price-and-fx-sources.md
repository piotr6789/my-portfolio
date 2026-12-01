# ADR-0004: Pluggable price sources; NBP for FX

- Status: accepted (2026-11-30); provider choice for prices still open (M5)

## Context
Need FX (USD/EUR/GBP→PLN) and prices for NASDAQ/NYSE, Euronext Amsterdam, LSE and
later GPW. Several free sources have restrictive or unclear terms for automated use
(see `04-data-sources.md`).

## Decision
- FX: **NBP Web API** (official, free, also the tax-relevant rate), cached in DB.
- Prices: behind a `PriceProvider` interface with a provider chain per exchange.
  Always-available providers first: manual entry and price-from-Open-Positions-export.
  One HTTP provider is selected after a coverage test on the owner's real tickers.
- Stooq is not used; Yahoo only as an explicit opt-in personal fallback.
- Every price carries `as_of` and `source`; UI shows staleness.

## Consequences
The app is useful on day one without any paid or grey-area source; automation is an
incremental upgrade.
