# 04 — Data sources

Findings below come from the planning conversation (secondary sources, **not yet
verified by running code**). Re-verify each provider with a real request during the
providers milestone and update this doc. Not legal advice; for a private,
non-commercial app the provider's terms of service are what matter.

## FX rates

| Source | Verdict | Notes |
|---|---|---|
| **NBP Web API** (`api.nbp.pl`) | **Use** | Official, free, no key. Table A: USD, EUR, GBP… Also the legal basis for tax conversion. Cache every fetched rate in DB. |

## Price sources

| Source | Verdict | Notes |
|---|---|---|
| Stooq | **Avoid** | Reported (2020 announcement) to have stopped supporting automated downloads; captcha. Do not scrape. |
| Yahoo Finance / yfinance | Grey area | Undocumented API; ToS forbids automated scraping. Only as an opt-in, personal-use fallback behind the provider interface. |
| Twelve Data (free "Basic") | Candidate for US | US equities, forex, crypto; ~8 req/min, ~800/day **[unverified]**. Read ToS for personal use. |
| EODHD (free) | Candidate for EU/UK/GPW | End-of-day; ~20 req/day, 1y history **[unverified]**; exchange codes e.g. `.WAR` (GPW), `.AS` (Amsterdam), `.LSE` (London). Free-plan coverage of these exchanges **unverified** — check with an exchange-list request. |
| Alpha Vantage (free) | Fallback | ~25 req/day; `.LON` style symbols; coverage unverified. |
| Price from XTB *Open Positions* export | **Always-available fallback** | Fully legal, offline; manual refresh. Verify the export actually contains a market price. |
| IBKR | Future | Prices from IBKR data when IBKR is integrated. |
| Manual entry | Always | Per-instrument manual price override with date. |

### Plan

1. Build `PriceProvider` interface + `ManualPriceProvider` + `OpenPositionsExportProvider` first.
2. Add one HTTP provider (decide between Twelve Data / EODHD after a coverage test
   against the owner's real tickers). Chain providers per exchange.
3. Cache all prices in the DB with `as_of`; refresh at most once per day per symbol;
   respect rate limits with a budget counter; show stale-price warnings.

## Symbol mapping

XTB symbols differ from provider symbols (`AAPL.US`, `PKN.PL`, and London/Amsterdam suffixes
— **unverified**, read from real export). Maintain a mapping table
`instrument ↔ provider_symbol (per provider)`. Unmapped → "needs attention" list in UI.
UCITS ETFs can list on several exchanges/currencies: map each explicitly and verify.

## Currency/price pitfalls

- LSE quotes in **GBX** (pence). Handle via `price_unit` (see `03-calculations.md` §2).
- XTB may quote price/currency differently than the exchange; verify on real export.
- Per-position `price as_of` date is mandatory in the UI (holidays differ per exchange).

## API keys

Stored in `.env` (gitignored), documented in `.env.example`. Never log keys.
