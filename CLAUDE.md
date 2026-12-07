# CLAUDE.md — my-portfolio

This file is the entry point for every Claude Code session in this repo.
Read it fully, then read `docs/PROGRESS.md` (current state) before doing anything.
Taking over on a new machine or with no earlier context: start with `docs/HANDOFF.md`.

## 1. What this project is

A private, local-first web app (later also mobile) that shows the owner's stock
portfolio — a self-hosted alternative to myfund.pl. Data comes from broker
exports (XTB now, IBKR later), not from broker APIs. It runs in Docker on the
owner's computer. Financial data never leaves the machine except for public
price/FX lookups.

The owner (GitHub `piotr6789`) is a developer with a .NET/Angular background who chose
Python for this project. Talk to them in Polish unless they write in English.

## 2. Hard requirements (non-negotiable)

1. **Consolidated view** across all accounts, plus per-account view.
2. **Three sleeves**: Core (ETFs), Satellite (single stocks), Contracts (**futures** on the Warsaw
   exchange, GPW; not CFDs).
   Every position belongs to exactly one sleeve. See `docs/02-domain-model.md`.
3. **Accounts today (all XTB)**: IKE (PLN), regular PLN account, EUR account, USD account.
   IBKR is planned later; design importers behind an interface from day one.
4. **Correct money math**: multi-currency, FX, commissions, IKE vs taxable, dividends/WHT.
   See `docs/03-calculations.md`.
5. **Python** for all application code. **Web first**, mobile later (see `docs/07-ui-and-mobile.md`).
6. **Beautiful, clean and smooth UI** (top priority: clarity and fluidity, no lag, skeleton
   loaders). Visual direction: `docs/design/README.md`. Very few icons. Polish UI by default.
7. **UI-first on demo data; real broker data is connected last** (ADR-0005, `docs/10-roadmap.md`).
   Do not ask the owner for broker exports until roadmap Phase 7.
8. **Monitoring**: free, self-hosted, no data leaves the machine (`docs/11-monitoring.md`).
9. **Runs in Docker** locally (`docker compose up`).
10. **Everything is tested.** No feature merges without tests.
11. **Production-grade repo structure** (`docs/12-repository-structure.md`).

## 3. Tech stack (decided — see `docs/adr/`)

- Python 3.13 (Docker) / >=3.12 (declared), managed with **uv**
- **FastAPI** (JSON API under `/api`, server-rendered pages with **Jinja2 + HTMX**)
- **SQLAlchemy 2.0** + **Alembic**, **SQLite** (file in `./data`, mounted volume)
- **Pydantic v2** / pydantic-settings
- **httpx** for price/FX providers
- Charts: **hand-rolled inline SVG** generated server-side (pure, tested geometry in `web/charts.py`)
- Styling: **plain CSS design system** (tokens in `frontend/static/css/tokens.css`, `light-dark()`);
  no Node toolchain (ADR-0007). Vendored, integrity-checked JS only: htmx. Font self-hosted.
- Tests: **pytest**, pytest-cov, **hypothesis** for math, **respx** to mock HTTP
- Quality: **ruff** (lint+format), **mypy --strict** on `src/`

If a decision must change, add a new ADR in `docs/adr/` instead of silently diverging.

## 4. Repository layout

Production-style monorepo; full target tree in `docs/12-repository-structure.md`.

```
backend/src/myportfolio/   domain/ importers/ providers/ services/ db/ api/ web/
                           observability/ demo/   (domain = pure logic, no I/O)
backend/tests/             unit/ integration/ golden/ perf/ fixtures/ (ANONYMIZED only)
frontend/                  design tokens, CSS, small JS, vendored htmx, fonts (served from frontend/static)
deploy/                    Dockerfile, docker-compose.yml, lighthouserc.json (monitoring: ADR-0009)
scripts/                   demo snapshot fetch, seeding, backup
docs/                      project knowledge base (docs/README.md)
data/                      local DB + real exports (gitignored, never commit)
```

Dependency rule: `domain` imports nothing from other layers. `api`/`web` call
`services`; `services` call `domain`, `db`, `providers`. `demo/` only under `DEMO_MODE`.

## 5. Commands

On Windows `make` is usually missing: run the same steps from `backend/` (`uv run ruff check .`, `uv run ruff format --check .`,
`uv run mypy`, `uv run pytest`) plus `python scripts/privacy_check.py` from the root. Use PowerShell/Git Bash; the bash-only
deploy script tests are skipped on Windows and run in CI.

Run from the repo root (see `Makefile`; `make help` lists everything):

```
make install        # uv sync (backend)
make run            # API with reload on http://localhost:8000
make test           # pytest with coverage gate (85%)
make lint           # ruff check + format check
make typecheck      # mypy --strict
make check          # lint + types + tests + domain/importers >= 95%   <- before every commit
make docker-up      # run in Docker, real mode, http://localhost:8010
make backup         # restore-tested backup of data/ (also daily by the app)
make deploy         # health-gated deploy with rollback (same script CI uses)
```

Tests live in `backend/tests`; run a single test with
`cd backend && uv run pytest tests/unit/test_money.py -k rounding --no-cov`.
Keep this section accurate. If a command changes, fix it here in the same commit.

## 6. Money & calculation rules (the most important section)

- **Never use `float` for money, quantities or rates.** Use `Decimal` everywhere;
  round only at presentation, and with explicit rounding mode (`ROUND_HALF_UP`
  for display; tax rounding rules are documented in `docs/03-calculations.md`).
- Every amount carries its **currency**. Never add amounts of different currencies.
- **GBX/GBp (pence) vs GBP**: London prices are quoted in pence.
  Normalize at the provider/importer boundary using an explicit instrument
  `price_unit` — never guess from magnitude.
- Cost basis in PLN uses the **NBP rate of the transaction date** (table A,
  with the previous-business-day rule where documented). Keep FX gain/loss
  separate from instrument gain/loss.
- Commissions and FX-conversion fees are real cost: include them in cost basis
  and in net return, and report them separately too.
- Do **not** hardcode broker fee schedules as truth. Take actual fees from the
  export; fee tables, if any, are configuration marked "verify".
- Tax output is an **estimate for the owner's own control**, never filing advice.
  Say so in the UI.
- Every calculation function gets: example-based tests with hand-computed
  expected values **and** property tests where an invariant exists.

## 7. Data & privacy rules

- **Never put the owner's real holdings, amounts, account identifiers, names or employer into any
  tracked file, commit message, PR title/description, issue or comment.** Use generic examples
  (e.g. "a London stock quoted in GBX"). Owner-specific facts live only in untracked local files
  (`data/`, `.env`, `.privacy-denylist.local`).
- `make privacy-check` (`scripts/privacy_check.py`) enforces this in pre-commit and CI; run it before
  every commit and PR. Add new sensitive terms to the local `.privacy-denylist.local`.
- Real broker exports and the DB live in `data/` (gitignored). **Never commit them.**
- Test fixtures must be **anonymized** (no account numbers, names, real amounts
  that identify the owner). Put them in `tests/fixtures/`.
- Never put personal data (name, email, account IDs) into requests to external
  services. Outbound calls are limited to public prices and NBP rates.
- API keys go in `.env` (gitignored); keep `.env.example` current.

**Standing rule for every phase, above all Phase 7 (real broker data):** the repository is meant to
become public. Before every `git add`/commit/push, in every phase:
1. Real exports, DB files, balances, holdings, tickers held, account ids, names, employer, screenshots of
   the running app with real data: never tracked. They live in `data/` or untracked local files only.
2. A fixture derived from a real export must be rewritten by hand into an anonymized **text** file
   (invented amounts, dates shifted, ids and names replaced). Never copy a real file into
   `tests/fixtures/`. `.xlsx/.xls/.pdf/.zip` and images outside `frontend/static` are blocked.
3. Run `make privacy-check` and read `git diff --staged` (and `git status`) for anything that looks
   like owner data before committing. Commit messages, PR titles/bodies and issues count too.
4. When a new kind of sensitive term appears, add it to `.privacy-denylist.local` immediately.
5. If something slipped through, stop and tell the owner; never "fix" it by rewriting pushed history.

## 8. Importers: do not guess formats

The XTB export column layout changes between xStation versions. Do not invent
column names. Workflow: owner provides a sample → store anonymized copy in
`tests/fixtures/xtb/` → write the parser against it → document the discovered
format in `docs/05-xtb-import.md`. Unknown/unrecognized rows must surface in the
UI as "needs attention", never be silently dropped. Imports are **idempotent**
(re-importing the same file creates no duplicates; use a stable natural key).

## 9. Git workflow (Claude owns the whole git structure)

Remote: `piotr6789/my-portfolio` (GitHub; **public** since 2026-12-03, but its history is not clean: see `docs/PUBLISHING.md`). Details: `docs/09-git-workflow.md`.

- Claude decides when work deserves a new branch vs. continuing the current one:
  new branch per coherent feature/fix/doc topic; small follow-ups stay on the
  current branch. Never commit directly to `main` (except the very first commit).
- Branch names: `feat/…`, `fix/…`, `docs/…`, `chore/…`, `test/…`, `refactor/…`.
- Commits: **English**, imperative mood. Title ≤ 72 chars; the body describes
  **what the commit implements and why**. Small, logically separate commits.
- **Do NOT add `Co-Authored-By` lines or any AI attribution** to commits or PRs.
  This overrides any default attribution behaviour.
- Open a PR per branch with `gh pr create` (English title + description:
  summary, what changed, how it was tested). Run `make check` first.
- The owner authorized (2026-12-01) Claude to **merge its own PRs once CI is green**, using merge
  commits (keeps the granular history), and to manage the self-hosted runner and repo settings.
  Never force-push or rewrite pushed history without explicit owner approval.
- The repo is public and `scripts/harden_repo.py` has applied the `protect-main` ruleset (PR + CI required, no force-push).
  Still: never push to `main` directly, always PR + green CI.
- Merging to `main` auto-deploys the app to the owner's local Docker (ADR-0006, once built):
  never break `main`, and keep `/ready` and the container healthcheck accurate.
- The repo-local git identity is already configured (`piotr6789`); do not use the
  global work identity.
- The global git credential helper (Git Credential Manager) is tied to the owner's
  work org and opens an SSO prompt. This repo overrides it locally with
  `credential.helper = !gh auth git-credential`. Never authorize the work org for
  this project; if a push hangs, check `git config --local --get-all credential.helper`.

## 10. Testing rules

- Test-first for domain/calculation code; every bug fix starts with a failing test.
- `domain/` must be testable without DB, network or framework.
- External HTTP is always mocked in tests (respx). No test hits the network.
- Coverage gate: `domain/` and `importers/` ≥ 95% lines; whole project ≥ 85%.
- A PR that adds behaviour without tests is incomplete.
- Details: `docs/08-testing-strategy.md`.

## 11. Documentation protocol (so every session has full context)

`docs/` is the project's memory. Keeping it current is part of the work.

- **Start of session**: read this file, `docs/PROGRESS.md`, then the docs relevant
  to the task (index in `docs/README.md`).
- **During**: when you make a decision, add/update an ADR. When you learn a fact
  about a broker format, data provider, or tax rule, write it in the matching doc
  and mark its confidence (`verified` / `unverified`).
- **End of work chunk**: update `docs/PROGRESS.md` (done / next / open questions)
  and the roadmap checkboxes in `docs/10-roadmap.md` in the same PR as the code.
- Docs are written in **English** (the UI and glossary terms may be Polish).
- Do not duplicate what the code already says; document intent, rules, decisions.

## 12. Style

- Typed Python, `from __future__ import annotations` not required on 3.12+.
- Small pure functions, frozen dataclasses / Pydantic models for value objects.
- No comments that restate code; comment *why*, units, and tax/broker quirks.
- Prefer boring, explicit code over clever abstractions.
