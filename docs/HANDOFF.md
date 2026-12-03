# HANDOFF — for the next engineer or model

Written 2026-12-03 for someone who takes over this repository on a **different computer** with no memory of
earlier sessions. Read this file first, then `CLAUDE.md` (rules), `docs/PROGRESS.md` (log) and
`docs/10-roadmap.md` (checkboxes). Everything here is derived from the repo and the owner's decisions; items
marked **unverified** have not been confirmed against a real source.

## 1. What the project is

A local-first web app that shows the owner's stock portfolio from **XTB statements** (xStation XLSX exports),
as a self-hosted alternative to a portfolio-tracking site. Python 3.13, FastAPI + Jinja2 + HTMX, SQLAlchemy +
SQLite, plain CSS and server-side SVG charts. It runs in Docker on the owner's computer; financial data never
leaves the machine except public price and NBP-rate lookups (tickers and dates only).

Owner: GitHub `piotr6789`, a developer with a .NET/Angular background. **Talk to them in Polish** unless they
write English. Docs and commits are English. The UI is Polish.

## 2. State in one paragraph

Phases 0-7 and 9 of the roadmap are done (monitoring through the central hub, ADR-0009): engineering foundation, design system, demo dataset, the
calculation engine, all screens, UX/accessibility/performance budgets, the real XTB data pipeline, the Crypto
sleeve. **Real mode works end to end** (import → prices → screens → PIT-38 estimate → display currency PLN/USD/EUR →
background price refresh). About 900 tests, ~98% coverage, `make check` green, CI green (Windows is supported), merge to `main`
auto-deploys. Docker defaults to real mode on port 8010, a verified backup is written daily, and the app is
plugged into `my-monitoring` and the App Launcher. What is left is mostly verification against
the broker's own screens, PIT-38 depth and the optional mobile phase. See section 7.

## 3. Setting up on a new computer

The owner's real data is **not in git** and must be provided by hand. Never ask for it through git.

1. Install `uv`, Docker, `gh`, `make`. Clone `piotr6789/my-portfolio`.
2. Git identity must be the repo-local one (`piotr6789`), not a work identity. The global credential helper on
   the owner's old machine belonged to a work org and opened SSO prompts; this repo overrides it locally with
   `credential.helper = !gh auth git-credential`. Check `git config --local --get-all credential.helper` if a
   push hangs. Authenticate with `gh auth login` as `piotr6789`.
3. `make install`, then `make check` (privacy + lint + types + tests + coverage gates). It must pass before any work.
4. Create `.env` from `.env.example` (gitignored). Free API keys are needed for prices: Twelve Data (US
   listings) and EODHD (Warsaw and other European listings). **Ask the owner for the keys.** Without them real
   prices cannot be fetched.
5. Create `.privacy-denylist.local` (gitignored, one term per line: the owner's account numbers, names, employer,
   and the tickers they hold). `scripts/privacy_check.py` reads it in pre-commit and CI. The
   old file did not travel with git, so **ask the owner for the list** and extend it whenever new sensitive
   terms appear. It is not reproduced here on purpose.
6. The owner supplies their statements (a ZIP from xStation per account). Put them in `data/imports/`
   (gitignored). File names must start with `PLN_`, `EUR_`, `USD_`, `IKE_` or `IKZE_` (the prefix tells the
   account). ZIPs are opened automatically.
7. Run locally in real mode:
   `cd backend && MYPORTFOLIO_DATA_DIR=../data MYPORTFOLIO_DEMO_MODE=false uv run uvicorn --factory myportfolio.main:create_app --port 8010`.
   Open `/import`, press "Importuj wyciągi", then "Odśwież ceny". Both are idempotent.
8. **Self-hosted runner.** `deploy.yml` runs on a self-hosted GitHub Actions runner labelled `myportfolio`, on
   the machine where the app runs (ADR-0006), with `shell: bash` (Git Bash on Windows). Other apps keep their
   runners in `C:ctions-runner-<name>` and start them from a Startup shortcut; do the same for this one,
   otherwise merges to `main` queue the deploy job forever. Deploys never run for pull requests.
   Set the repository variable `PORTFOLIO_HOME` to the production folder (`C:/projekty/my-portfolio-prod`, holding
   `data/` and `.env`) so a deploy and the launcher use the same data.
9. Docker: `make docker-up` (real mode, http://localhost:8010). The container reads `${PORTFOLIO_HOME:-..}/.env` for
   the keys and `${PORTFOLIO_HOME:-..}/data`. It joins the shared `monitoring` network (alias `myportfolio-app`).
   On Windows there is no `make`: see the Commands note in CLAUDE.md.

## 4. Rules that must not be broken

- **Privacy (CLAUDE.md section 7).** Never put real holdings, tickers held, amounts, account ids, names or the
  employer into any tracked file, commit message, PR text or issue. Real exports and the DB live in `data/`.
  Test fixtures are **invented** text (see `backend/tests/fixtures/xtb/statement_usd.json`). Before every
  commit: `make privacy-check` and read `git diff --staged`. In tests use made-up tickers (a previous session
  caught itself using a held one). If something slips, stop and tell the owner; never rewrite pushed history.
- Money is `Decimal`, never `float`. Every amount carries a currency. Cost basis uses NBP rates.
- Git: branch per topic, never commit to `main`, English imperative commits that say what and why, **no
  Co-Authored-By or AI attribution lines** (the owner's rule overrides any tool default), PR per branch, `make
  check` first, merge with merge commits after CI is green (the owner authorised this), never force-push.
- Update `docs/PROGRESS.md` and the roadmap checkboxes in the same PR as the code.
- Tax output is an estimate for the owner's own control, never advice (the UI says so).
- Decide, do not guess formats: an importer follows a real sample; unknown rows surface in the UI.

## 5. How the real-data pipeline works (the parts that are easy to misunderstand)

- **Ledger is the truth.** Immutable entries (`domain/ledger.py`) with a natural key
  `<account id>:<XTB operation id>` make imports idempotent. FIFO lots, NBP table A rates (previous business day).
- **Parser** (`importers/xtb/parser.py`) finds columns by header name, never position. **Mapper**
  (`mapper.py`) turns records into entries. Decisions: the account comes from the file-name prefix; an explicit
  fee-free `FxConversion` accompanies foreign trades (the spread is inside XTB's rate); dividends are joined with
  their withholding tax; dividend corrections cancel their originals; a split is **inferred** from the open
  quantity and the price jump and reported for confirmation; a purchase missing from the cash operations
  (a spin-off or a free share) becomes a `Receipt` (a lot with a cost, **no cash movement**) rebuilt from
  Closed Positions at XTB's open price.
- **Warnings** appear on `/import`. After the owner has checked one, add a distinguishing piece of its text to
  `data/imports/confirmed.txt` (one per line, `#` comments) and it stops being shown.
- **Prices** (`services/market_refresh.py`, `real_context.py`): real closes only for instruments held today;
  for sold ones the value history follows the owner's trade prices (approximate). The latest quote
  (Twelve Data `/price`, EODHD `/real-time`) is stored as today's price.
- **Auto refresh** (`services/auto_refresh.py`): once a day a full refresh, then quotes during each provider's
  session (US 15:30-22:00 Warsaw time every `MYPORTFOLIO_REFRESH_MINUTES`, default 60; Europe 9:00-17:30 every
  double that). EODHD allows only 20 calls a day: a persistent counter (`data/cache/eodhd_budget.json`) stops
  at 19. Switch off with `MYPORTFOLIO_AUTO_REFRESH=false`. Tests disable it in `tests/conftest.py`.
- **Display currency** PLN/USD/EUR is a cookie; PLN figures are converted at the latest NBP rate in the view
  layer only. The PIT-38 tab is always PLN.
- **PIT-38 estimate** (`domain/tax.py`, tab "Podatek" on Konta): per year, FIFO gains and losses of taxable
  accounts at 19%, plus the top-up on foreign dividends (credit capped at 19%). IKE and IKZE are excluded.
  Losses are not carried over between years (**unverified** rule set; see `docs/03-calculations.md`).
- **IKE limit** lives in `domain/limits.py`. 2026 matches the broker's "remaining limit" figure. A year not in
  the table shows no limit; add the next year's figure when it is published.
- **Golden test** `backend/tests/golden/test_real_portfolio.py` runs an invented statement through the whole app
  with hand-computed expected values. It already caught one real bug; keep it green and extend it when
  behaviour changes.

## 6. Known issues, blockers and open decisions

1. **Totals differ from the broker by 0.3-0.8%.** Compared at the same minute, cash matched to within a few
   hundredths but market values were slightly higher. Probable causes (**unverified**): the broker values long
   positions at bid or its own FX rate while we use the last trade and the NBP rate. To settle it, compare per
   position (price, quantity, value) at the same minute; the owner can supply screenshots, which must never be committed.
2. **Negative cash in the statements.** One account's own statement goes slightly negative for months after a
   fractional purchase; the importer reports it and does not alter amounts. The owner has not explained it.
3. **Spin-off cost basis.** The rebuilt lot uses XTB's open price, which is not necessarily the tax cost (Polish
   demerger rules split the old cost between both companies). The owner decided **not** to adjust it, so profit
   is not understated; revisit only if they get the allocation.
4. **Docker real mode** is the default now; with no statements imported the dashboard shows the empty state
   linking to `/import`. A daily verified backup goes to `data/backups/` on the same disk: copy it elsewhere.
5. **No authentication.** The app is safe only on `localhost` (`MYPORTFOLIO_BIND=127.0.0.1`). Phone access over
   the network needs HTTPS and a login first (Phase 8).
6. **Free plan limits.** Twelve Data free covers US listings only, 8 requests a minute, 800 a day. EODHD free is
   20 calls a day. The owner does not want to pay for anything: do not propose paid plans.
7. **Futures** (GPW contracts): the domain and demo support them, but there is **no real importer**; the owner
   has no contracts yet. Do not invent the export format; wait for a sample.
8. **Repository is public** (as of 2026-12-03; `CLAUDE.md` still says private) **but its history is not clean**:
   early commits and old PR refs hold owner-specific wording and removed third-party screenshots (see
   `docs/PUBLISHING.md`). GitHub keeps `refs/pull/*`, so rewriting does not help. The tree and all recent PR
   text were audited clean. If a clean public showcase is wanted, publish a squashed copy to a **new**
   repository. Ask the owner what they intend before doing anything about it.
9. **Tool permission prompts.** On the old machine an automatic safety check sometimes refused `git push` right
   after real numbers had been printed in the session. Keep real numbers out of tool output where possible
   (print aggregates, not holdings), push in a separate step, and ask the owner to run the push if blocked.
10. Two Dependabot PRs are open (Python base image 3.15, Grafana). The Grafana one is obsolete (the stack moved to the
    hub, ADR-0009) and can be closed; the Python jump needs a real compatibility run.
11. Several assumptions are **unverified** and listed on the Settings screen: margin rate, withholding rates,
    FX spread, the NBP day-before rule. Verify before relying on tax numbers (ideally with an accountant).

## 7. What to do next, in order

1. **Verify against the broker** per position at one moment (see 6.1), then fix whatever systematic difference
   remains (bid versus last trade, FX source). Extend the golden test with the finding.
2. **UX on real data** (Phase 6 follow-ups): the period return and chart for instruments that have been sold
   (their history is only approximate). Freshness and error states exist now.
3. **PIT-38 depth**: loss carry-over across years, rounding to whole zloty, and a check of the rules with
   the owner's accountant. Keep the "estimate only" labelling.
4. **Futures importer** when the owner has a statement with contracts (store an anonymised text copy in
   `tests/fixtures/`, document the format in `docs/05-xtb-import.md`, then write the parser).
5. **Mobile** (Phase 8: PWA over HTTPS with login). Optional; the owner postponed it.
6. **IBKR importer** behind the existing importer interface (`docs/06-ibkr-import.md`), when the owner opens an account.
7. Decide about a clean public showcase repository (6.8).

## 8. Quick orientation

```
make install | make run | make check | make docker-up | make deploy     # make help lists all
backend/src/myportfolio/{domain,importers,providers,services,db,api,web,demo,observability}
backend/tests/{unit,integration,golden,fixtures}     frontend/static (CSS, JS, fonts)
docs/  (knowledge base)     deploy/ (Dockerfile, compose, monitoring)     scripts/
```

Dependency rule: `domain` imports nothing else; `api`/`web` call `services`; `services` call `domain`, `db`,
`providers`; `demo/` is used only under demo mode. Coverage gates: whole project 85%, `domain/` and `importers/`
95%.

Quick health check after setup: `make check`, then start real mode (section 3.7) with the statements the owner
provides, import, refresh prices, and confirm the dashboard, `/accounts?view=tax` and `/import` all render.
