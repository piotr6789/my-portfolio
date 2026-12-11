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

### Verified coverage (probe on 2026-12-01, free plans)

One daily-close request per market, using the keys from the local `.env`:

| Market | Provider | Result |
|---|---|---|
| US stocks and US-listed ETFs (NASDAQ, NYSE) | Twelve Data | **Works**. Latest bar was the previous trading day. |
| Euronext Amsterdam, LSE, Warsaw (GPW) | Twelve Data | **Not available** on the free plan (HTTP 404). |
| Warsaw stocks (`.WAR`) | EODHD | **Works**, prices in PLN. |
| Euronext Amsterdam (`.AS`) | EODHD | **Works**, prices in EUR. |
| London (`.LSE`) | EODHD | **Works**, prices are in **pence (GBX)**. |
| XETRA ETFs (`.XETRA`) | EODHD | **Works**, prices in EUR. |
| FX (USD, EUR, GBP, CHF to PLN) | NBP | Official, free, no key (table A). |

Facts that shape the design: EODHD bills **failed calls too** and allows 20 per day, so clients enforce a
call budget and the snapshot script caches every response locally. Twelve Data allows 8 requests per
minute, so calls are spaced by a rate limiter. EODHD takes its token only as a query parameter, so request
URLs are never logged (httpx request logging is silenced) and never appear in error messages.

Licensing note: the committed demo snapshot contains provider prices. Check the providers' terms before
publishing the repository (see the checklist in `PROGRESS.md`).

### Demo snapshot

`make demo-snapshot` (script `scripts/fetch_demo_snapshot.py`) builds `backend/src/myportfolio/demo/snapshot.json`:
about a week of daily closes for the 37 demo instruments (as of the latest day every market has, 2026-11-27),
NBP rates for USD, EUR and GBP, and synthetic futures. EODHD responses (including failures, which are
billed) are cached under `data/cache/providers`, so a re-run never repeats a call. Keys are read from the
git-ignored `.env`; nothing secret is printed or stored in the snapshot (a test checks that).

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

## Price history (verified 2026-12-11)

- Twelve Data `time_series` is **split-adjusted by default**; we ask for `adjust=none`, because the ledger holds
  the quantities of the day and applies splits itself.
- Sold instruments are backfilled once each (`services/history_backfill.py`), most recently sold first, only if
  sold within the last year. With EODHD the backfill leaves 12 calls untouched until the European close and 2
  afterwards, so it can take days. An instrument the provider does not know keeps the estimate from trade
  prices, and the dashboard says so.

Since 2026-12-11 missing history can be filled from Yahoo Finance, opt-in (ADR-0010,
`services/full_history.py`, `providers/yahoo.py`). It only writes days that have no price yet.
