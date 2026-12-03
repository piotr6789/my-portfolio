# ADR-0009: Plug into the central monitoring hub instead of shipping our own stack

Status: accepted (2026-12-03). Supersedes the `monitoring` Compose profile planned in `docs/11-monitoring.md`.

## Context
The first plan was an opt-in Prometheus + Grafana profile in this repository. Meanwhile the owner built
`piotr6789/my-monitoring`, one Prometheus, Loki, Alloy and Grafana as code, already watching two other apps,
with a convention for new ones (shared `monitoring` Docker network, `monitoring.*` labels, a launcher-managed
scrape target, dashboards and rules kept in the hub).

## Decision
This app exposes metrics and logs and registers with the hub; it ships no monitoring containers.
Dashboards and alert rules for it live in `my-monitoring`; the App Launcher catalog carries its scrape target.
The metric names are a contract, pinned by a test.

## Consequences
- One Grafana for everything and no second ~1 GB stack; the app deploys with or without the hub installed
  (the network is created by whichever project starts first).
- A change to a metric name needs the matching change in the hub (the hub's post-deploy smoke test catches it).
- `deploy/monitoring/` and the `monitoring` profile are removed.
