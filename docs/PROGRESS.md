# PROGRESS — living status

> Update this file at the end of every work chunk, in the same PR as the code.

## Update 2026-12-07 (merged and deployed on the Windows PC)

- Everything below is merged and deployed. The self-hosted runner `portfolio-pc` lives in
  `C:\actions-runner-portfolio` and starts from a Startup shortcut; production data and keys are in
  `C:\projekty\my-portfolio-prod`. The owner's statements are imported there.
- The first Windows deploy failed in the pre-deploy backup (GNU tar and drive letters); fixed.
- Next: the owner reviews the warnings on `/import`, turns Monitoring on in the App Launcher, and compares
  positions with the broker at one moment.

## Update 2026-12-03 (Docker real mode, backups, monitoring hub)

- Docker defaults to **real mode** on host port **8010** (8000 is MyInvoices). `PORTFOLIO_HOME` points compose at a
  production folder holding `data/` and `.env`; the deploy workflow reads it from the repository variable of the
  same name.
- Daily **restore-tested backup** of `data/` into `data/backups/` (`services/backup.py`, `web/backup_job.py`),
  `make backup`, `make backup-verify`, `scripts/backup.py restore`.
- Phase 4 done by plugging into the central hub `my-monitoring` (ADR-0009): metrics contract, Web Vitals beacon,
  container labels and network alias, Lighthouse budgets in CI. Dashboards and rules live in the hub; the
  App Launcher catalog carries the scrape target.

## Update 2026-12-03 (taking over on Windows, Phase 5 closed)

- The project now runs and tests on Windows (tzdata, UTF-8 file IO, woff2 MIME type, LF line endings).
- Phase 5 is closed: friendly error pages (`web/errors.py`), a data-freshness notice and a "Ceny: dziś HH:MM"
  pill in real mode (`services/freshness.py`; stored price time plus an in-memory record of refresh failures
  with quota / provider / network reasons), and toasts when an htmx request fails.

## Update 2026-12-03 (auto refresh)

- Prices refresh by themselves in real mode (needs the API keys in `.env`; Docker passes `../.env` to the
  container). Budget: Twelve Data 800 calls/day (hourly US quotes cost about 7 per run), EODHD 20/day
  with a persistent counter in `data/cache/eodhd_budget.json` (one call kept spare). No paid plan is needed.
- IKE limit lives in `domain/limits.py`; 2026 is verified against the broker's remaining-limit figure.
- Compared with the broker screens at the same minute: IKE cash within 0.02 PLN; market values were
  0.3-0.8% higher (we use last trade prices, the broker probably values at bid and its own FX rate).

## Update 2026-12-03 (golden test)

- Golden E2E test found a real bug: a purchase rebuilt from Closed Positions used to take cash that never
  moved. It is now a `Receipt` entry (no cash); a re-import replaces the old rows automatically.
- The empty dashboard links to the import screen.

## Update 2026-12-03 (later)

- Latest quotes (Twelve Data `/price`, EODHD `/real-time`) price held instruments during the day.
- PIT-38 estimate for taxable accounts (`/accounts?view=tax`). The cost basis of a spin-off position still needs the
  demerger allocation before the estimate for it is reliable.

## Update 2026-12-03 — Phase 7 (real data) wired end to end

- Real mode: statements dropped in `data/imports/` (zip or xlsx, file-name prefix PLN_/EUR_/USD_/IKE_/IKZE_)
  are imported idempotently from `/import`; "Odśwież ceny" fetches closes of held instruments and NBP rates.
  Data lives in `data/myportfolio.db`; demo keeps `demo.db`. Start with `MYPORTFOLIO_DEMO_MODE=false`.
- Display currency PLN/USD/EUR (cookie): PLN figures are converted at the latest NBP rate; percentages and
  native-currency prices are not converted.
- Checked against the owner's own screenshots: position counts match; totals are within about 0.2%, the
  rest being end-of-day closes versus live prices. Open: real-time quotes, confirm the inferred split and
  the rebuilt free share, futures format (no contracts yet), PIT-38 estimate, golden E2E.

## Current state (2026-12-01)

> **Phase 0 and Phase 1 are done and approved by the owner.** Next: Phase 2 (demo dataset), which needs
> the owner's free Twelve Data and EODHD API keys in a local `.env`.


- Repo `piotr6789/my-portfolio` (private). All work so far is merged to `main` through PRs with green CI
  (#1-#17); merging to `main` auto-deploys to the owner's Docker via the self-hosted runner.
- **Phase 0 done**: repo structure, tooling, Docker, CI + security + deploy workflows (health-gated, rollback,
  old image cleanup), logging, metrics, `Money`, privacy guard.
- **Phase 1 done**: design tokens (light/dark), component gallery `/design`, SVG charts, dashboard
  prototype with htmx period switching, skeleton loaders and a scrollable positions list.
- **Phase 2 done**: provider clients (Twelve Data, EODHD, NBP), the committed market snapshot (as of
  2026-11-27), the ledger model in `domain/ledger.py`, a deterministic synthetic ledger (5 accounts, 128
  entries, 2025-02 to 2026-11), demo mode (Docker default) with a banner and `/api/demo/summary`.
- **Phase 3 engine done**: FX policy, FIFO lots with an exact instrument/FX/fee split and the portfolio valuation
  (positions, cash, sleeves, accounts) and futures (FIFO contracts, mark-to-market, margin estimate) are built
  and cross-checked on the demo ledger, plus returns (XIRR), dividends with withholding tax, the fee report
  and IKE tracking. **The dashboard now shows engine output** (prototype data removed): the period return
  excludes deposits (Modified Dietz), the chart is the engine's value history and positions include futures.
  **Phase 5 started**: the Portfele screen (`/sleeves`) shows each sleeve's holdings with the instrument/FX/fee
  split, and the Konta screen (`/accounts`) with Dywidendy and Opłaty tabs. Monitoring (Phase 4) is postponed
  by the owner; position detail (lots, trades, realized results, dividends, price chart) is linked from the dashboard and the
  sleeves table. Settings (key status without values and the list of unverified assumptions), Import (empty state) and
  Instruments (read-only) are done. Left for Phase 5: target allocation and instrument editing, which need the
  database.
- Branch protection is unavailable on a private free repo; discipline and CI replace it.
- Known: `fastapi.testclient` prints a deprecation warning about `httpx`; a suggested `httpx2`
  package was NOT installed (unverified). Revisit when FastAPI/Starlette documents the migration.

## Crypto sleeve (`feat/crypto-sleeve`, roadmap Phase 9)

Done: `Sleeve.CRYPTO`, the "Crypto" tick on `/instruments`, 8 demo crypto listings with real prices (snapshot
45 instruments, ledger 147 entries), tab/card/target for Crypto. Decisions: Crypto is never a default sleeve (an
explicit owner choice, or the snapshot `sleeve` hint while seeding); targets cover Core/Satellite/Crypto and a
missing target counts as 0% once any is set; Contracts still have no target. Real broker data will arrive with
the owner's own ticks in Phase 7.

## Phase 7 started (`feat/xtb-statement-parser`)

Done: stdlib XLSX reader, the XTB statement parser/reconciler and the mapper to ledger entries (new `Interest` and `StockSplit` entries, an IKZE account kind), with tests on invented fixtures. The
owner's first statements (PLN, IKE, EUR, USD) parse without unknown rows; two real quirks were found and
documented in `docs/05-xtb-import.md`: a position without its purchase row, and a split visible only in
Open Positions. Next: persist imports (idempotent), real prices and NBP rates, the import screen with a preview, switching the app to real data, and a display-currency switch (PLN/USD/EUR at the current rate). Real files stay in `data/` (gitignored); `make privacy-check` passes.

## Owner decisions so far

- Web first, mobile later (PWA first; native decision after real data).
- Production-grade repo structure; free self-hosted monitoring (`11-monitoring.md`).
- Style inspired by third-party reference screenshots (not stored in the repo): tidy, airy, donut charts with weight chips,
  pill-shaped gain/loss, **few icons**. Top priority: clarity and smoothness, fluid loaders.
- Contracts = **futures** (GPW), not CFDs.
- Demo data: real tickers + one day of closing prices; futures prices generated (labelled demo).
- Real XTB samples are NOT needed until Phase 7.

## Before making the repo public (checklist)

- DONE: third-party screenshots removed from the tree; docs generalized (no held tickers/names).
- **History is not clean**: the screenshots and earlier wording exist in git history and in
  `refs/pull/*` (GitHub keeps PR refs even after force-pushes). For a public showcase, publish from a
  **fresh repository** (squashed history of the final tree) instead of flipping this one public.
- The demo snapshot (Phase 2) contains provider prices; check Twelve Data and EODHD terms for
  redistribution, or replace it with synthetic prices, before publishing.
- Self-hosted runner: `deploy.yml` runs only on `push` to `main`, never on PRs. Once public, also set
  "Require approval for all outside collaborators" for workflows.
- Branch protection for `main` is unavailable on a private free repo (GitHub returns 403). Once
  public (or on Pro) run `scripts/harden_repo.py`.
- Enable branch protection on `main` (require CI) and secret scanning.

## Next steps

1. Phase 3: calculation engine on the demo ledger (test-first; hand-computed expected values).
2. Then Phase 4 monitoring, Phase 5 screens on real engine output.

## Open questions for the owner

1. Free API keys for Twelve Data and EODHD (Phase 2).
2. Which broker holds the GPW futures (needed for the importer in Phase 7)? Which series (kept
   in a local, untracked file, not in the repo)?
3. Target allocation (Core/Satellite %) shown as drift? Benchmark for returns? (optional)
4. Account names mapping (IKE / PLN / EUR / USD) — names only.

## Decisions log (summary — details in `adr/`)

- ADR-0001: Python + FastAPI + Jinja2/HTMX + SQLite, local Docker (UI stack gate in Phase 1).
- ADR-0002: `Decimal` for all money; explicit currency on every amount.
- ADR-0003: Imports from broker exports; no broker APIs/credentials stored.
- ADR-0004: Price sources behind an interface; NBP for FX.
- ADR-0005: Demo-first development; real data last.
- ADR-0006: Merge to `main` auto-deploys via self-hosted runner, health-gated, old image removed.

## Session log

- 2026-11-30 — Project bootstrap: repo, git workflow, `CLAUDE.md`, docs set.
- 2026-12-01 — Phase 0 implemented (see current state).
- 2026-12-01 — Roadmap v2, design direction, monitoring and repo-structure docs,
  futures instead of CFDs, ADR-0005.

## Database foundation (branch `feat/database-foundation`)
- Done: models, initial Alembic migration, text decimals, ledger codec, idempotent repository, schema-drift test (ADR-0008).
- Wired (`feat/app-on-database`): demo mode opens `data/demo.db` (separate from the future real `myportfolio.db`), migrates it, stores the generated ledger (replaced when the generator changes, via a fingerprint in `meta`) and the engine reads the ledger back from it; `/ready` checks the database.
- Market data in the database (`feat/prices-and-instruments-in-db`): instruments, closes (as quoted, text) and NBP rates are stored and read back as a snapshot; the owner's sleeve per instrument is kept across refreshes. Real provider fetching and the DB price cache come with Phase 7.
- Instrument editing (`feat/instrument-editing`): sleeve and provider symbol per instrument, validated, stored, and every derived view is rebuilt; POSTs are same-origin only (no login yet).
- Target allocation (`feat/target-allocation`): Core/Satellite targets (sum 100) are stored; Pulpit and Portfele show the deviation in pp and the amount to buy or sell. Decision: Contracts have no target, because their value is only the unrealized result, not committed capital, so a portfolio share would be meaningless. Decided by the owner (2026-12-03): no margin-based target for contracts for now; revisit in Phase 7 when the broker's real margin requirements are known.
- Web version feature-complete on demo data; remaining before real data: Phase 4 monitoring (postponed by the owner) and Phase 7.

## Phase 6 (branch `feat/ux-polish`)
- Done: accessibility tests and fixes (duplicate h1 on the gallery), PWA (manifest, icons, offline shell), payload budgets, table scroll hint.
- Phase 6 is closed for the web version. The real-phone check and PWA install over HTTPS belong to Phase 8 (mobile), by the owner's decision: the web version must work 100% first.

## Going public (audit of 2026-12-02)
- Current tree and all PR texts: clean against the local denylist. History: commits up to `44335eb`
  contain owner-specific wording (docs, `CLAUDE.md`, one test) and four third-party screenshots;
  85 commits carry the owner's e-mail as author (accepted by the owner).
- Done on `chore/harden-public-repo`: workflow safety test, deploy limited to `main`,
  `scripts/harden_repo.py`, stricter privacy guard (unreadable formats and stray images blocked),
  `docs/PUBLISHING.md`, standing privacy rule in `CLAUDE.md` section 7.
- Published on 2026-12-03 by flipping this repository (the owner accepted the old history). `scripts/harden_repo.py` applied: fork-PR approval, read-only token, secret scanning with push protection, Dependabot alerts, `protect-main` ruleset. License changed to MIT.
