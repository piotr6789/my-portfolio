# 11 — Monitoring and observability

Goal: know the app is healthy **and smooth**, with free, self-hosted tools. No data leaves the machine.
Decision: [ADR-0009](adr/0009-central-monitoring-hub.md): this app does **not** ship its own Prometheus
and Grafana; it plugs into the central hub, the repository `piotr6789/my-monitoring`.

## What the app provides (always on)

- **Structured JSON logs** (`structlog`) with request id, route, status and duration. No amounts or account
  identifiers. The container carries `monitoring.logs=true` / `monitoring.app=myportfolio` so the hub's Alloy
  ships them to Loki.
- **`/health`** (process alive) and **`/ready`** (data directory writable, database reachable).
- **`/metrics`** in Prometheus format, **counts, states and timestamps only** (never tickers, amounts or
  account names). The names below are pinned by `tests/integration/test_metrics_contract.py`, because the hub's
  dashboards and alert rules query them.

| Metric | Meaning |
|---|---|
| `http_requests_total`, `http_request_duration_seconds` | traffic by route template, status and latency |
| `myportfolio_build_info{version}` | the running version |
| `myportfolio_domain_metrics_up` | 1 when the app could read its own state for the gauges below |
| `myportfolio_demo_mode`, `myportfolio_data_loaded` | demo or real data; whether a portfolio is loaded |
| `myportfolio_ledger_entries` | number of ledger entries |
| `myportfolio_prices_last_update_timestamp_seconds` | when stored prices were last refreshed (real mode) |
| `myportfolio_price_refresh_failing`, `myportfolio_price_refresh_last_error{reason}` | the latest refresh failed; reason is `quota`, `provider` or `network` |
| `myportfolio_price_refresh_runs_total{kind,outcome}` | refresh runs: kind `full`/`quotes`/`manual`, outcome `ok`/`error` |
| `myportfolio_provider_daily_calls_used` | calls spent today on the provider with the 20-call daily limit |
| `myportfolio_import_files`, `myportfolio_import_issues` | statements seen and rows needing attention in the last import |
| `myportfolio_last_backup_timestamp_seconds`, `myportfolio_backup_failing` | the daily restore-tested backup |
| `myportfolio_web_vital_{lcp,fcp,ttfb,inp,cls}{page}` | browser Web Vitals, one histogram per metric, per known page |

Web Vitals come from `frontend/static/js/vitals.js` (the browser's own observers, no third party), sent with
`sendBeacon` to `POST /api/telemetry/vitals`. The page label is an allowlist, so it cannot grow the series count.

## What the hub provides (repository `my-monitoring`)

Prometheus (scrape, 30-day retention, alert rules), Loki + Alloy (logs), Grafana (read-only dashboards as code,
one folder per app plus *Platform*). This app's part there: `grafana/dashboards/MyPortfolio/`,
`prometheus/rules/myportfolio.yml`, and a catalog entry in the App Launcher
(`metrics: myportfolio-app:8000`, job and app `myportfolio`) which writes the scrape target while the app's
Monitoring switch is on. Plugging in an app is described in the hub's `docs/ADDING-AN-APP.md`.

## Alerts (rules live in the hub)

App down; domain metrics unavailable; prices stale (no refresh for 36 h in real mode); price refresh failing;
daily provider budget nearly spent; backup stale or failing; 5xx rate; slow requests; import rows needing
attention. No notification channel is configured: the owner looks at Grafana / Prometheus.

## Frontend smoothness

- Web Vitals above, with a Grafana panel per metric and page.
- Payload budgets (HTML, CSS, JS gzipped) are enforced by tests in CI (`tests/integration/test_pwa_and_a11y.py`).
- Lighthouse CI against the seeded demo app: see the `lighthouse` job in `.github/workflows/ci.yml`
  (performance and accessibility budgets; a PR that breaks them fails).

## Backups (operational)

`data/` (database + statements) is the only state. In real mode the app writes a **restore-tested backup once
a day** into `data/backups/` (`services/backup.py`: SQLite's online backup, then the archive is restored into a
temporary folder and checked with `PRAGMA integrity_check`; 14 are kept). By hand: `make backup`,
`make backup-verify`, and `uv run python ../scripts/backup.py restore <archive>` with the app stopped (the data
being replaced is moved aside, never deleted). The deploy script also archives `data/` before every deploy.
Keep a copy of `data/backups/` outside this computer if the data matters: a backup on the same disk does not
survive the disk.
