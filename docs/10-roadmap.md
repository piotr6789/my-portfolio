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
- [x] Dockerfile + docker-compose (+ `monitoring` profile with Prometheus and Grafana)
- [x] CI (lint, types, tests+coverage, docker build + smoke test), security workflow, Dependabot, PR template
- [x] `/health`, `/ready`, JSON structured logs, `/metrics`, request IDs
- [x] `Money` / `Currency` / price unit value types with property tests
- [~] **Continuous deployment** (ADR-0006) — workflow and script done; runner install pending (owner): merge to `main` automatically builds the image,
      replaces the running container, verifies health, then deletes the old image
  - [ ] Install the self-hosted runner on the owner's machine (launchd service, label `myportfolio`) and verify the first real deploy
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
- [ ] **Gate:** owner approves look and smoothness (run `make run`, open `/` and `/design`); HTMX stack confirmed or switched (ADR)

## Phase 2 — Demo dataset
- [ ] `scripts/fetch_demo_snapshot.py`: one-day closing prices from a legal provider
      (needs the owner's free API keys), stored as a committed JSON snapshot
- [ ] Instruments: 8 ETFs, 8 GPW stocks, 8 US (Nasdaq/NYSE), 6 Europe (incl. a
      London stock quoted in GBX), 8 GPW futures
- [ ] Synthetic accounts (IKE, PLN, EUR, USD, + futures account) and ledger, marked "demo"
- [ ] Futures prices generated from the underlying snapshot (no free source), marked "demo"
- [ ] Seed command + `DEMO_MODE` banner

## Phase 3 — Calculation engine (domain)
- [ ] Ledger entries, lots, FIFO, NBP FX conversion (from snapshot, provider later)
- [ ] Valuation, PLN cost basis, P/L split (instrument vs FX), fees
- [ ] Sleeves Core / Satellite / Contracts; consolidated and per-account snapshots
- [ ] Futures: multiplier, tick size, daily mark-to-market, margin, expiry/roll
- [ ] XIRR; dividend model with WHT; IKE contribution tracking
- [ ] Coverage gates: `domain/` ≥ 95%

## Phase 4 — Monitoring
- [ ] `docker compose --profile monitoring`: Prometheus, Grafana, Loki, Alloy
- [ ] Provisioned Grafana dashboards (API latency/errors, imports, price freshness, web vitals)
- [ ] Browser Web Vitals beacon → `/metrics`
- [ ] Lighthouse CI + performance budgets in the pipeline

## Phase 5 — Screens (on demo data)
- [ ] App shell + navigation, loading/empty/error states
- [ ] Dashboard, sleeve views, accounts, position detail
- [ ] Dividends, fees, instruments mapping editor
- [ ] Import screen (empty state, preview, issues list)
- [ ] Settings (theme, display currency, targets, API keys status)

## Phase 6 — UX polish
- [ ] Accessibility pass (contrast, keyboard, reduced motion)
- [ ] Responsive layouts, PWA manifest and offline shell
- [ ] Performance audit against budgets (LCP/INP/CLS), no jank on phone over LAN

## Phase 7 — Real data
- [ ] Owner provides anonymized XTB samples
- [ ] XTB importers: Cash Operations, Closed/Open Positions (IKE, PLN, EUR, USD)
- [ ] NBP FX provider with DB cache; price provider chosen by coverage test (ADR)
- [ ] GPW futures importer (broker/export format to be confirmed with owner)
- [ ] Dividends/WHT from exports, PIT-38 estimate (taxable accounts)
- [ ] Golden E2E fixture verified by hand against XTB UI

## Phase 8 — Mobile
- [ ] PWA hardening; decide native (Flutter / React Native) based on real need
