# PROGRESS — living status

> Update this file at the end of every work chunk, in the same PR as the code.
> Keep "Current state" and "Next steps" true; older detail belongs in the history below.

## Current state (2026-12-11)

- Roadmap Phases 0-7 and 9 are done, except the GPW futures importer. Real mode works end to end: statement
  import, price and NBP-rate refresh (automatic), all screens, PIT-38 estimate, display currency PLN/USD/EUR.
- Deployed on the owner's Windows PC (http://localhost:8010). Merging to `main` auto-deploys through the
  self-hosted runner `portfolio-pc` (`C:\actions-runner-portfolio`, started from a Startup shortcut);
  production data and keys are in `C:\projekty\my-portfolio-prod`.
- Daily restore-tested backup into `data/backups/`; monitoring goes through the central hub `my-monitoring`
  (ADR-0009).
- Runtime is Python 3.15 (Docker and local `.python-version`); the declared minimum stays 3.12. A local `uv`
  older than 0.13 does not know the final 3.15 releases: run `uv self update`.
- The repository is public since 2026-12-03 and hardened with `scripts/harden_repo.py` (`protect-main`
  ruleset, secret scanning, Dependabot alerts). Its early history is not clean, see `PUBLISHING.md`.

## Next steps

Done 2026-12-18: newer xStation exports name the sale cash leg `Stocks/ETF sale`, which the importer did not
know, so sales were skipped and the position stayed open (fixed with an alias; re-import the statements to
book the missing sales). The dashboard holdings list shows the units held for each instrument.

The focus is polishing the web app.

1. Polish the web app from the owner's feedback while using it.

Done 2026-12-29: the comparison chart can be shown in money: value, net capital and the same money in the
indices.

Done 2026-12-28: the holdings list counts the current position only (a complete sale starts it over), with
the same percentage rule as the sleeves.

Done 2026-12-28: a sleeve's percentage is its result over the money put into it, not over all purchases.

Done 2026-12-28: the sleeve cards on the dashboard (and the phone screen) show the result for the period
chosen on the value card.

Done 2026-12-28: London shares quoted in pence were valued as dollars (about a hundred times too much on
the value chart). The quote provider now confirms each London listing's currency and unit, the statements
are re-read to correct stored trades, and real-mode prices divide pence by 100 (docs/05).

Done 2026-12-11: the phone screen `/m` (PWA start page; value, sleeves, holdings, last figures kept on the
phone). Still to do by the owner: Tailscale on the PC and phones, then install the PWA (`docs/07-ui-and-mobile.md`).

Done 2026-12-11: the holdings list has its own period switch and shows what each instrument earned; the
TWR/MWR switches appear only for periods of three months or more.

Done 2026-12-11: the value card shows the plain result over the money paid in; TWR and MWR are behind
two switches. The index comparison stays time-weighted.

Done 2026-12-11: returns as on FundStat: the value card shows the money-weighted and the time-weighted
return, and the comparison with indices uses the time-weighted one (docs/03).

Done 2026-12-11: a dashboard card with the result over time next to S&P 500 and WIG (own period switch).
EODHD serves `WIG.INDX` on the free plan, but only about a year of it; the older part is filled once from
bankier.pl, so the whole-period view has WIG too.

Done 2026-12-11: the period switch always sits under the value; donut slices show the full name and
the result on hover. All figures were recomputed independently from the statements and raw prices.

Done 2026-12-11: moves between own accounts no longer count as deposits and withdrawals; the whole-period
return is the result over the money paid in.

Done 2026-12-11: dashboard periods YTD and whole period; full price history from Yahoo (opt-in, ADR-0010);
amount tooltips on the dividend bars; the sleeve screen shows the same since-the-start figure as the dashboard.

Done 2026-12-11: returns are computed in the chosen viewing currency (docs/03), and changing it keeps the
chosen period.

Done 2026-12-11, first round of that feedback: pages switch instantly with a skeleton (`js/nav.js`); the
period buttons reload only the value card; the dashboard sums an instrument across accounts and its ring shows
every company
(badges around it); sleeve cards show the result since the portfolio began; IKE cost is the PLN actually paid;
smaller type in Inter / the Apple system font. Crypto stays a per-instrument tick on `/instruments`.

Done 2026-12-11: today's value uses a current FX rate; sold instruments get real price history (the European
ones arrive over several days within the free limit).

On the owner's side: export fresh statements (positions opened after the last import are missing), review the
warnings on `/import` and turn Monitoring on in the App Launcher.

## Broker comparison (2026-12-11, European session open, US closed) — verified

- Quantities and average open prices match the broker for every position that was in the imported statements,
  including the position with the inferred split.
- Market value differences, largest first:
  1. FX: we value at the last NBP table A rate (previous business day), the broker at a current rate. About
     0.4% on USD that day, 0.1% on EUR.
  2. European quotes lag the broker's by some minutes, up to about 1% on a volatile name (delayed free
     quotes; the delay itself is **unverified**).
  3. US prices outside the session: ours is slightly higher than the broker's, mostly under 0.1%, at most
     0.6% (probably bid versus last trade, **unverified**). With the broker's own price and rate the values
     match to the grosz.
- The broker's cost in PLN is 0.1-0.6% above ours: expected, ours uses NBP rates for the cost basis.

## Postponed by the owner (2026-12-11)

- **PIT-38 depth** (loss carry-over, rounding to whole zloty): the current estimate is good enough for now.
- **GPW futures importer**: there are no contracts at any broker, so the Contracts sleeve stays empty. The owner
  will provide a sample after the first purchase, probably in a few months. Do not invent the format.
- **IBKR importer**: no IBKR data expected in the coming months.

## Known issues

- One account's own statement shows slightly negative cash for a while; the importer reports it and does not
  alter amounts.
- The cost basis of a spin-off position uses the broker's open price, not a demerger allocation (owner's
  decision: leave it).
- No authentication: the app is safe on `localhost` only.
- Tests print a `StarletteDeprecationWarning` about `httpx` in `TestClient` (the suggested `httpx2` package is
  **unverified** and not installed) and some `ResourceWarning: unclosed database` from SQLite.
- Unverified assumptions (margin rate, withholding rates, FX spread, NBP day-before rule) are listed on the
  Settings screen.

## Owner decisions

- Web first, mobile later (PWA first; native decision after real data).
- Production-grade repo structure; free self-hosted monitoring (`11-monitoring.md`). No paid data plans.
- Style: tidy, airy, donut charts with weight chips, pill-shaped gain/loss, **few icons**. Top priority:
  clarity and smoothness, fluid loaders.
- Contracts = **futures** (GPW), not CFDs.
- Targets cover Core/Satellite/Crypto; Contracts have no target, because their value is only the unrealized
  result, not committed capital.
- Crypto is never a default sleeve: it is an explicit tick on `/instruments`.

## Decisions log (summary — details in `adr/`)

- ADR-0001: Python + FastAPI + Jinja2/HTMX + SQLite, local Docker.
- ADR-0002: `Decimal` for all money; explicit currency on every amount.
- ADR-0003: Imports from broker exports; no broker APIs/credentials stored.
- ADR-0004: Price sources behind an interface; NBP for FX.
- ADR-0005: Demo-first development; real data last.
- ADR-0006: Merge to `main` auto-deploys via self-hosted runner, health-gated, old image removed.
- ADR-0007: Plain CSS and server-side SVG, no Node toolchain.
- ADR-0008: SQLite schema through Alembic, decimals stored as text.
- ADR-0009: Monitoring through the central hub `my-monitoring`.

## History

- 2026-12-11 — Current FX rate for today's value; real closes for sold instruments; Twelve Data history no
  longer split-adjusted; real data loads even when an instrument has no price on the latest day.
- 2026-12-11 — Prices and backups had stopped: the deploy script ran the container as Git Bash's user id, which
  could not write files created by the image's user. On Windows the container now keeps the image's user.
- 2026-12-11 — The deploy failed after a runner restart: `bash` resolved to WSL's. The workflow now puts Git
  Bash first on `PATH` on Windows.
- 2026-12-11 — Python 3.13 -> 3.15; all open Dependabot updates applied (FastAPI, pydantic-settings,
  SQLAlchemy, Hypothesis, uvicorn, `actions/upload-artifact`).
- 2026-12-07 — First deployment on the Windows PC with the owner's statements imported. The first deploy failed
  in the pre-deploy backup (GNU tar and drive letters); fixed.
- 2026-12-03 — Docker defaults to real mode on port 8010 (`PORTFOLIO_HOME` points compose at the production
  folder); daily backup; Phase 4 monitoring. Windows support; Phase 5 closed (error pages, freshness notice).
  Automatic price refresh within the free plans (Twelve Data 800 calls/day, EODHD 20/day with a persistent
  counter). Golden E2E test, which found that a purchase rebuilt from Closed Positions took cash that never
  moved (now a `Receipt` entry). Latest quotes, PIT-38 estimate, display currency. Repository made public;
  license MIT.
- 2026-12-02 — Public-readiness audit: tree and PR texts clean, history not.
- 2026-12-01 — Phases 0-3 and 6: foundation, design system (approved by the owner), demo dataset, calculation
  engine, database, instrument editing, target allocation, accessibility and PWA, Crypto sleeve, XTB parser.
- 2026-11-30 — Project bootstrap: repo, git workflow, `CLAUDE.md`, docs set.
