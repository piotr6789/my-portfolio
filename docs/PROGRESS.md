# PROGRESS — living status

> Update this file at the end of every work chunk, in the same PR as the code.

## Current state (2026-12-01)

> **Phase 1 is built and waiting for the owner's review** (the gate): run `make run` and open `/` and
> `/design`, in light and dark, on desktop and a phone-width window. Feedback on look, smoothness and
> density decides what changes before Phase 2.


- Repo created (private, `piotr6789/my-portfolio`). PR #1 (foundation docs) and #2 (roadmap, design,
  monitoring) are open; PR #3 (Phase 0) is stacked on them.
- **Phase 0 complete in code**: repo structure, uv/ruff/mypy/pytest, `Money`/`Currency`/price units,
  structured logging, Prometheus metrics, request IDs, `/health` `/ready` `/metrics`, Docker image,
  compose with monitoring profile, CI + security + deploy workflows, deploy script with rollback.
- Pending owner action: install the self-hosted GitHub runner (label `myportfolio`) so deploys
  run automatically; CI has not run on GitHub yet (first run happens with PR #3).
- Known: `fastapi.testclient` prints a deprecation warning about `httpx`; a suggested `httpx2`
  package was NOT installed (unverified). Revisit when FastAPI/Starlette documents the migration.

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
- Confirm LICENSE choice (currently all rights reserved).
- Self-hosted runner: `deploy.yml` runs only on `push` to `main`, never on PRs. Once public, also set
  "Require approval for all outside collaborators" for workflows.
- Branch protection for `main` is unavailable on a private free repo (GitHub returns 403). Once
  public (or on Pro) run `scripts/protect-main.sh`.
- Enable branch protection on `main` (require CI) and secret scanning.

## Next steps

1. Phase 1: design system + dashboard prototype (gate: owner approval, HTMX vs React decision).
2. Phase 2: demo snapshot — **needs the owner's free API keys** (Twelve Data for US,
   EODHD for Europe/GPW) placed in local `.env` (never committed).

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
