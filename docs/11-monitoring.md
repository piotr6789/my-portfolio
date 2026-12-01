# 11 — Monitoring and observability

Goal: know the app is healthy **and smooth**, with free, self-hosted tools. No data
leaves the machine (this rules out cloud error trackers such as hosted Sentry).
Configuration details are to be verified when implemented (Phase 0 and Phase 4).

## Tier 1 — always on (lightweight, in the app)

- **Structured JSON logs** (`structlog`) with request ID, route, status, duration; no
  personal/financial values in logs (amounts, account numbers are redacted).
- **`/health`** (process alive) and **`/ready`** (DB reachable, migrations applied).
- **`/metrics`** in Prometheus format: HTTP latency/error histograms, DB query time,
  import duration and row counts (new/duplicate/issue), price freshness (age per
  source), FX cache age, provider rate-limit budget.
- **Request correlation**: `X-Request-ID` propagated to logs.

## Tier 2 — optional `docker compose --profile monitoring`

| Component | Role |
|---|---|
| Prometheus | Scrapes `/metrics` |
| Grafana | Dashboards + alerts (provisioned as code in `deploy/monitoring/`) |
| Loki + Alloy | Collects container logs |
| Tempo + OpenTelemetry | Tracing — later, only if needed |

Full stack is heavy (~1 GB RAM), hence opt-in. Dashboards: API latency/errors,
import runs, price/FX freshness, web vitals, container resources.

## Frontend smoothness

- A tiny script reports **Web Vitals** (LCP, INP, CLS) and slow long tasks to
  `/api/telemetry/vitals` → exposed in `/metrics`.
- **Lighthouse CI** in GitHub Actions against the seeded demo app; budgets (localhost):
  LCP < 1.5s, INP < 100ms, CLS < 0.05, JS payload per page within a set limit.
  A PR that breaks a budget fails.
- Playwright smoke test records navigation timing for key screens.

## Alerting (local)

Grafana alerts to the UI/notification channel the owner prefers (start: none, dashboards
only). Candidates: stale prices > 3 days, import failures, error rate spike.

## Backups (operational)

The `data/` directory (DB + raw imports) is the only state. Document and test a
one-line backup/restore; add a "last backup" indicator later.
