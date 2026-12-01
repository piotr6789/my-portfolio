# PROGRESS — living status

> Update this file at the end of every work chunk, in the same PR as the code.

## Current state (2026-11-30)

- Repo created (private, `piotr6789/my-portfolio`).
- Foundation docs + `CLAUDE.md` written.
- No application code yet (skeleton comes in the next PR).

## Next steps

1. Project skeleton: uv/pyproject, FastAPI app factory, `/health`, pytest, ruff, mypy,
   Dockerfile, docker-compose, Makefile, CI (GitHub Actions).
2. Core value types in `domain/` (Money, Currency, Quantity) with property tests.
3. **Owner action needed:** provide an XTB export sample (see "Open questions" #1)
   so the importer can be written against the real format.

## Open questions for the owner

1. **XTB samples**: export of *Cash Operations*, *Closed Positions*, *Open Positions*
   from one account (anonymize account numbers). Which file types: CSV or XLSX?
2. **"Contracts" sleeve**: assumed to mean CFDs on XTB (margin, swaps, leverage).
   Confirm — or is it futures/other? This changes the P&L model (`docs/02-domain-model.md` §5).
3. **Sleeve assignment**: assumed default by instrument type (ETF→Core, stock→Satellite,
   CFD→Contracts) with a manual override per instrument. Confirm.
4. **Target allocation** (e.g. 70/30 Core/Satellite): wanted as a feature (drift view)?
5. **Benchmark** for returns comparison (e.g. MSCI World in PLN)? Optional.
6. Which XTB account IDs map to IKE / PLN / EUR / USD (names only, no numbers needed).

## Decisions log (summary — details in `adr/`)

- ADR-0001: Python + FastAPI + Jinja2/HTMX + SQLite, local Docker.
- ADR-0002: `Decimal` for all money; explicit currency on every amount.
- ADR-0003: Imports from broker exports; no broker APIs/credentials stored.
- ADR-0004: Price sources behind an interface; start with NBP (FX) + one price provider.

## Session log

- 2026-11-30 — Project bootstrap: repo, git workflow, `CLAUDE.md`, docs set.
