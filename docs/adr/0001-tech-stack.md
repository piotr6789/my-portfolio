# ADR-0001: Tech stack — Python, FastAPI, Jinja2 + HTMX, SQLite, Docker

- Status: accepted (2026-11-30)

## Context
Owner wants all code in Python, a clean web UI first and mobile later, running in
Docker on their own computer. Owner's background is .NET/Angular; maintainability
and testability matter more than framework novelty. Data is small (one person's
portfolio).

## Decision
- **FastAPI** for API + HTML routes; **Jinja2 + HTMX** for server-rendered UI,
  **Tailwind** for styling, **ECharts** for charts.
- **SQLAlchemy 2 + Alembic** on **SQLite** (single file in a mounted volume).
- **uv** for dependency management, **ruff** + **mypy** + **pytest**.
- Single Docker container via docker-compose.

## Alternatives considered
- Streamlit / NiceGUI / Reflex: faster to prototype but weaker control over polished
  layout, testing and a clean API contract for a later mobile client.
- Django: capable, but heavier than needed; FastAPI + typed layers fit the pure-domain
  architecture better.
- SPA (Angular/React) + API: best UI ceiling but violates the "Python code" goal and
  adds a build chain; may be revisited if HTMX proves limiting.
- Postgres: unnecessary for a single-user local app; SQLite file is trivially backed up.

## Consequences
Python-only stack; UI interactivity limited to HTMX-level (adequate for dashboards).
Mobile follows via PWA first (`07-ui-and-mobile.md`).
