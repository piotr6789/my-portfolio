# MyPortfolio

**A private, local-first investment portfolio tracker, built with production-grade engineering practices.**

Consolidates positions from multiple brokerage accounts (IKE retirement account, taxable
PLN/EUR/USD accounts, futures) into one clean view, splits them into **Core (ETFs)**,
**Satellite (single stocks)**, **Crypto** and **Contracts (futures)** sleeves, and does the
multi-currency, fee and tax arithmetic that spreadsheets usually get wrong.
Think of a self-hosted alternative to myfund.pl: your financial data never leaves your machine.

[![CI](https://github.com/piotr6789/my-portfolio/actions/workflows/ci.yml/badge.svg)](https://github.com/piotr6789/my-portfolio/actions/workflows/ci.yml)
[![Security](https://github.com/piotr6789/my-portfolio/actions/workflows/security.yml/badge.svg)](https://github.com/piotr6789/my-portfolio/actions/workflows/security.yml)
![Python](https://img.shields.io/badge/python-3.15-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-009688)
![Docker](https://img.shields.io/badge/docker-ready-2496ED)
![Types](https://img.shields.io/badge/mypy-strict-success)
![Status](https://img.shields.io/badge/status-in%20development-orange)

---

## Why this project exists

Existing trackers either send your data to a third party, ignore the details that matter to a
Polish investor (IKE, NBP exchange rates, FIFO tax lots, GBX-quoted London stocks), or are not
pleasant to use. This project is built around three ideas:

1. **Correct money math.** Exact `Decimal` arithmetic, an explicit currency on every amount,
   PLN cost basis at the NBP rate of the trade date, FX gains separated from price gains,
   commissions and conversion costs counted as real cost.
2. **Private by design.** Runs in Docker on your own computer. Positions come from broker
   export files, not from stored credentials. The only outbound calls are public price and FX
   lookups.
3. **Smooth and beautiful.** A calm, tidy interface with fluid loaders and performance budgets
   enforced in CI, so "feels fast" is measured rather than hoped for.

## What it does

- **Dashboard**: portfolio value and result over a chosen period (1D to the whole history), allocation
  ring, sleeve cards, what each holding earned over a period, dividends and accounts.
- **Returns**: the plain result over the money paid in; time-weighted (TWR) and money-weighted (MWR)
  returns on request for periods of three months or more.
- **Comparison with the market**: the portfolio's time-weighted line next to the S&P 500 and the WIG
  index, in the viewing currency.
- **Phone screen** (`/m`, the installed app's start page): value, sleeves, holdings and results, shown at once from
  the last remembered figures.
- **Screens** for sleeves (with target allocation), accounts (including the IKE yearly limit),
  dividends, fees, a PIT-38 estimate and single positions.
- **Statement import** (XTB), idempotent, with anything unrecognized listed for review.
- **Automatic prices** and NBP exchange rates, values shown in PLN, USD or EUR, daily restore-tested
  backups, installable as a web app.

## Status

In daily use on real data. It was developed **UI-first on a realistic demo dataset**, which is still
available as demo mode ([ADR-0005](docs/adr/0005-demo-first-development.md)).

| Phase | Scope | State |
|---|---|---|
| 0. Engineering foundation | Repo structure, tooling, Docker, CI/CD with auto-deploy, health, logs, metrics, `Money` type | Done |
| 1. Design system | Tokens, component gallery, charts, dashboard prototype | Done |
| 2. Demo dataset | Market snapshot, synthetic accounts and ledger, demo mode | Done |
| 3. Calculation engine | Lots/FIFO, FX, P/L split, futures, XIRR, dividends, fees, IKE | Done |
| 4. Monitoring | Metrics and Web Vitals, plugged into a central Prometheus/Loki/Grafana hub, Lighthouse budgets in CI | Done |
| 5. Screens | Dashboard, sleeves, accounts, dividends, fees, position detail, settings | Done |
| 6. UX polish | Accessibility, PWA, performance budgets | Done |
| 7. Real data | XTB importer, price providers, tax estimate | Done, except the futures importer |
| 8. Mobile | PWA with a light phone screen, reached over Tailscale | Built; needs Tailscale set up |
| 9. Crypto sleeve | A fourth sleeve for crypto-related listings | Done |

Full roadmap with checkboxes: [`docs/10-roadmap.md`](docs/10-roadmap.md).

## Architecture

```mermaid
flowchart LR
    subgraph Sources
        X[Broker exports<br/>XTB]
        N[NBP FX rates]
        P[Prices and<br/>index levels]
    end
    X --> I[importers]
    N --> PR[providers]
    P --> PR
    I --> L[(Ledger<br/>SQLite)]
    PR --> L
    L --> S[services]
    S --> D[domain<br/>pure calculations]
    S --> A[FastAPI<br/>JSON API + HTML]
    A --> UI[Web UI]
    A -. /metrics .-> M[Central monitoring hub<br/>Prometheus / Loki / Grafana]
```

- **Ledger as the source of truth**: immutable, normalized entries (buys, sells, dividends, fees,
  FX conversions, futures settlements). Positions, cost basis and returns are *derived* by
  replaying it, so fixing a calculation bug never requires re-entering data.
- **Pure domain layer**: all financial logic lives in `domain/`, free of I/O and frameworks,
  which makes it exhaustively testable.
- **Idempotent imports**: re-importing the same file creates no duplicates; unrecognized rows are
  surfaced for review instead of silently dropped.
- **Swappable data sources**: prices and FX sit behind interfaces; demo and real data share the
  same pipeline.

More detail: [`docs/01-architecture.md`](docs/01-architecture.md) and
[`docs/02-domain-model.md`](docs/02-domain-model.md).

## Tech stack

| Area | Choice |
|---|---|
| Language / runtime | Python 3.15, managed with [uv](https://docs.astral.sh/uv/) |
| Web | FastAPI, Jinja2 + HTMX, plain-CSS design system with tokens, server-rendered SVG charts |
| Data | SQLAlchemy 2, Alembic, SQLite |
| Quality | pytest, Hypothesis (property tests), pytest-cov, ruff, mypy `--strict`, pre-commit |
| Observability | structlog (JSON logs), Prometheus metrics and Web Vitals, central Grafana hub ([ADR-0009](docs/adr/0009-central-monitoring-hub.md)) |
| Delivery | Docker (multi-stage, non-root), GitHub Actions CI, health-gated auto-deploy |

Decisions and their trade-offs are recorded as ADRs in [`docs/adr/`](docs/adr/).

## Engineering practices

- **Test-first money math.** Example-based tests with hand-computed values *plus* Hypothesis
  property tests for invariants (associativity of money addition, GBX/GBP round trips, ...).
  Coverage gates: 85% overall, 95% for `domain/` and `importers/`.
- **Strict static analysis.** `ruff` with a broad rule set and `mypy --strict` on all source.
- **CI on every pull request.** Lint, types, tests with coverage, Docker build and a smoke test
  against the running container, dependency audit (`pip-audit`) and secret scan (gitleaks).
- **Continuous deployment to a local machine.** Merging to `main` triggers a self-hosted runner
  that builds a SHA-tagged image, replaces the container, waits for its healthcheck and then
  deletes the old image. If the new version is unhealthy it **rolls back automatically**. The
  control flow is covered by tests ([ADR-0006](docs/adr/0006-automatic-deployment.md)).
- **Observability from day one.** Structured JSON logs with request IDs, Prometheus metrics
  labelled by route template (low cardinality, no leaked identifiers), `/health` and `/ready`
  probes, and a central Prometheus + Loki + Grafana hub with dashboards and alerts as code.
- **Disciplined git history.** Small, logically separate commits with descriptive English
  messages, short-lived feature branches and pull requests with a template; Dependabot keeps
  dependencies current.
- **Documentation as a first-class deliverable.** A knowledge base in [`docs/`](docs/README.md)
  (requirements, architecture, calculations, data-source research, testing strategy, ADRs) kept in
  sync with the code.

## Getting started

Prerequisites: Docker, and [uv](https://docs.astral.sh/uv/) for development.

```bash
# Run the app in Docker, real mode (http://localhost:8010, API docs at /docs)
make docker-up

# Verified backup of the data directory (the app also does it daily)
make backup

# Development
make install     # install backend dependencies
make run         # API with auto-reload
make check       # lint + strict types + tests + coverage gates (what CI runs)
make help        # list all commands
```

Automatic deployment: with the self-hosted runner installed (see
[ADR-0006](docs/adr/0006-automatic-deployment.md)), every merge to `main` rebuilds the image,
replaces the container, waits for its healthcheck and removes the old image (`make deploy` runs the
same script by hand).

Operational endpoints: `GET /health` (liveness), `GET /ready` (readiness), `GET /metrics`
(Prometheus).

Configuration is via environment variables (see [`.env.example`](.env.example)): API keys for the price
providers (Twelve Data, EODHD) and an opt-in switch for unofficial sources of price history
([ADR-0010](docs/adr/0010-yahoo-price-history.md)). Local data and broker exports live in `data/` and are
git-ignored.

## Project structure

```
backend/        Python package (domain, importers, providers, services, db, api, web,
                observability, demo) and tests (unit, integration, golden, perf)
frontend/       Design tokens, styles, scripts and static assets
deploy/         Dockerfile, docker-compose, Lighthouse budgets
scripts/        Deployment and tooling scripts
docs/           Knowledge base: requirements, architecture, ADRs, design direction
.github/        CI/CD workflows, Dependabot, PR and issue templates
```

Dependency rule: `domain` imports nothing from other layers; `api`/`web` call `services`;
`services` call `domain`, `db` and `providers`. Details in
[`docs/12-repository-structure.md`](docs/12-repository-structure.md).

## Documentation

Start with [`docs/README.md`](docs/README.md). Highlights:
[vision and requirements](docs/00-vision-and-requirements.md) ·
[calculations](docs/03-calculations.md) ·
[data sources](docs/04-data-sources.md) ·
[testing strategy](docs/08-testing-strategy.md) ·
[monitoring](docs/11-monitoring.md) ·
[design direction](docs/design/README.md).

## Privacy and security

No broker credentials are stored. Real exports and the database stay in the git-ignored `data/`
directory, test fixtures are anonymized, logs never contain amounts or account identifiers, and
the repository history is scanned for secrets in CI. See [`SECURITY.md`](SECURITY.md).

Tax figures produced by the app are estimates for personal control, not tax advice.

## License

Released under the [MIT license](LICENSE).
