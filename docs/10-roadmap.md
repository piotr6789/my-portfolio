# 10 — Roadmap

Strategy: **UI first on realistic demo data, real data last** (ADR-0005). The whole
pipeline (ledger → engine → API → UI) runs on a seeded demo dataset from day one, so
connecting real broker data in Phase 7 is a source swap, not a rewrite.
Tick boxes in the PR that completes the item.

## Phase 0 — Engineering foundation
- [x] Private repo, git workflow, `CLAUDE.md`, docs
- [x] Roadmap, design direction, monitoring and repo-structure docs
- [x] Production repo structure (`backend/`, `frontend/`, `deploy/`, `scripts/`, `.github/`)
- [x] uv, ruff, mypy, pytest, pre-commit, Makefile
- [x] Dockerfile + docker-compose (joins the central monitoring hub, ADR-0009)
- [x] CI (lint, types, tests+coverage, docker build + smoke test), security workflow, Dependabot, PR template
- [x] `/health`, `/ready`, JSON structured logs, `/metrics`, request IDs
- [x] `Money` / `Currency` / price unit value types with property tests
- [x] **Continuous deployment** (ADR-0006): merge to `main` automatically builds the image,
      replaces the running container, verifies health, then deletes the old image
  - [x] Self-hosted runner installed on the owner's machine (launchd service, label `myportfolio`); first real deploys verified
  - [x] `deploy.yml`: trigger on push to `main` only (never on PRs); build and tag image with commit SHA
  - [x] `docker compose up -d` with the new tag; wait for container healthcheck (`/ready`)
  - [x] On success: remove previous image(s) (keep only the running one); on failure: keep the old
        container/image running (automatic rollback) and fail the workflow
  - [x] Pre-deploy backup of `data/` (DB migration step added with the database); deploy status visible in Actions

## Phase 1 — Design system and prototype (gate)
- [x] Final tokens (light + dark, contrast-tested), self-hosted font, icon sprite, app shell
- [x] Component gallery `/design` (cards, pills, segmented control, rows, skeletons, toasts…)
- [x] Donut with weight chips, area chart, bar chart (inline SVG, ADR-0007) + animations
- [x] Dashboard prototype on synthetic data (period switching, skeleton loaders, sleeves, holdings, dividends, accounts)
- [x] **Gate passed (2026-12-01):** owner approved the look; HTMX stack confirmed. Follow-up requested and done: all positions in a scrollable list

## Phase 2 — Demo dataset
- [x] `scripts/fetch_demo_snapshot.py` (`make demo-snapshot`): closing prices of 2026-11-27 from Twelve Data,
      EODHD and NBP, cached locally, stored as a committed JSON snapshot (45 instruments after Phase 9)
- [x] Instruments: 8 ETFs, 8 GPW stocks, 8 US (Nasdaq/NYSE), 5 Europe (incl. two London stocks
      quoted in GBX), 8 GPW futures
- [x] Synthetic accounts (IKE, PLN, EUR, USD, + futures account) and a 128-entry ledger (`demo/ledger.py`),
      with the ledger model in `domain/ledger.py` (entries, cash replay, positions)
- [x] Futures prices generated from the underlying snapshot (no free source), marked synthetic
- [x] `DEMO_MODE` banner, `/api/demo/summary`, `make demo-summary`. The ledger is generated in memory at startup;
      persisting it into SQLite arrives with the database (Phase 3/7)

**Phase 2 done.** Demo mode is the Docker default until real data exists (Phase 7).

## Phase 3 — Calculation engine (domain)
- [x] Ledger entries, lots, FIFO, FX rate policy (`domain/ledger.py`, `domain/lots.py`, `domain/fx.py`)
- [x] Valuation, PLN cost basis, P/L split (instrument vs FX), fees (`domain/portfolio.py`)
- [x] Sleeves Core / Satellite / Contracts; consolidated and per-account snapshots (futures valued in the next step)
- [x] Dashboard on engine output (`services/dashboard.py`, `web/dashboard_view.py`): headline value, period
      return excluding deposits (Modified Dietz), value history, sleeves, all positions, accounts, dividends
- [x] Futures: multiplier, FIFO contract lots, mark-to-market, margin estimate (`domain/futures.py`);
      daily settlement entries, tick size and expiry/roll arrive with real futures data
- [x] XIRR, dividends with withholding tax, fee report, IKE contribution tracking (`domain/returns.py`,
      `domain/income.py`); TWR waits for real price history
- [x] Coverage gates: `domain/` ≥ 95% (all domain modules are at 99-100%)

## Phase 4 — Monitoring (done, with the central hub, ADR-0009)
- [x] Plugged into `my-monitoring` (Prometheus, Loki + Alloy, Grafana) over the shared `monitoring` network; scrape
      target registered through the App Launcher catalog; logs opted in by container labels
- [x] Dashboards (folder *MyPortfolio*) and alert rules live in the hub repository
- [x] Browser Web Vitals beacon -> `/metrics` (`frontend/static/js/vitals.js`, `POST /api/telemetry/vitals`)
- [x] Lighthouse CI + performance budgets in the pipeline (`deploy/lighthouserc.json`)
- [x] App state gauges (price freshness, refresh failures and reasons, provider budget, import issues, backups)

## Phase 5 — Screens (on demo data)
- [x] App shell + navigation, loading/empty/error states (error pages for the browser, JSON errors kept for
      `/api` and probes, htmx failure toasts, price-freshness notice in real mode)
- [x] Dashboard and sleeve views (`/sleeves`: tabs, composition donut, holdings table with the instrument/FX/fee
      split, futures exposure and margin)
- [x] Accounts (`/accounts`: value, deposits, gain, XIRR, cash and IKE limits per account)
- [x] Position detail (`/positions/{account}/{symbol}`: lots, trades, realized results, dividends, price chart;
      linked from the dashboard and the sleeves table)
- [x] Dividends and fees (tabs of `/accounts`: withholding tax per company, monthly chart, fees by category and account)
- [x] Instruments screen (`/instruments`): kind, sleeve, currency, provider symbol and source; the sleeve
      (Core/Satellite) and provider symbol are editable and stored; futures stay in Contracts
- [x] Import screen (`/import`: import the statements, per-file report and issues list, price refresh status)
- [x] Settings (`/settings`: data mode, theme choice, API key status without values, the unverified
      assumptions, target allocation Core/Satellite/Crypto with deviation and rebalance amount on Pulpit and Portfele)

## Phase 6 — UX polish
- [x] Accessibility pass: WCAG AA contrast of every token pair in both themes is a test; structure checks on
      every page (one h1, skip link, labelled buttons, one current nav item); focus and reduced motion rules;
      scrollable tables are keyboard-focusable and show an edge shadow
- [x] Responsive layouts checked at phone width; PWA: manifest, icons (incl. maskable), service worker that
      caches only static assets and an offline page, never pages with financial data
- [x] Performance: payload budgets enforced by tests (HTML, CSS, JS gzipped). Moved to Phase 8 (mobile):
      the real-phone check over the LAN and installing the PWA over HTTPS; the web version comes first

## Phase 9 — Crypto sleeve
- [x] Fourth sleeve **Crypto** next to Core, Satellite and Contracts for crypto-related listings (companies and
      spot crypto ETFs on regular XTB/IBKR exchanges); a "Crypto" tick on `/instruments` moves a stock or ETF
      into it (futures can never be crypto); unticking returns it to the sleeve chosen in the select
- [x] Demo: 8 crypto listings (5 stocks, 3 ETFs) with real prices in the snapshot (45 instruments), traded in
      the demo ledger (147 entries); the snapshot carries an optional `sleeve` hint used only when seeding
- [x] Crypto tab on `/sleeves`, a Crypto card on the dashboard, a Crypto target in the settings (targets are
      Core/Satellite/Crypto; once any is set, an empty field counts as 0%)

## Phase 7 — Real data
- [x] Owner provides XTB samples (kept in `data/` only). Fixtures are hand-anonymized *text* files; follow
      the standing privacy rule in CLAUDE.md section 7 before every commit in this phase
- [x] Format analysis of the owner's first statements (docs/05-xtb-import.md): XLSX reader and parser by
      header name, typed records, issues for anything unknown, cross-sheet reconciliation
- [x] Mapper from records to ledger entries (explicit FX per foreign trade, inferred splits, interest
      entry, corrections, rebuilt purchases); cash reconciles with the statements
- [x] Idempotent DB import with a report screen (`/import`), real-data mode (`myportfolio.db`,
      `MYPORTFOLIO_DEMO_MODE=false`); real closes for held instruments, NBP rates stored in the DB
- [x] Display currency: show values and results in PLN, USD or EUR (each day at its own rate)
- [x] NBP FX provider with DB cache; prices: Twelve Data for US listings, EODHD for the rest (free-plan limits)
- [x] Automatic price refresh in real mode (`services/auto_refresh.py`): full refresh once a day, quotes during
      each market session (US hourly, Europe every 2 h, configurable), persistent EODHD daily budget; free plans only
- [ ] GPW futures importer (broker/export format to be confirmed with owner)
- [x] Dividends/WHT from exports, PIT-38 estimate (taxable accounts): Konta, tab Podatek
- [x] Golden E2E (`tests/golden`): invented statement through import, prices and screens, every headline
      figure worked out by hand. Still open: compare a real portfolio with XTB at the same moment

## Phase 8 — Mobile
- [x] Decision: PWA with its own light screen (`/m`), reached over Tailscale; no native app (ADR-0011)
- [x] Phone screen: value, sleeves and holdings per period; last figures kept on the phone for an instant start
- [ ] Set up Tailscale (PC and phones), `tailscale serve`, install the PWA and check it on a real iPhone and Android
