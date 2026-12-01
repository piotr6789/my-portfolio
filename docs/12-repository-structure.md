# 12 — Repository structure (target)

Production-style monorepo. Created in Phase 0; `CLAUDE.md` §4 must match this file.

```
my-portfolio/
├── .github/
│   ├── workflows/          ci.yml, security.yml, lighthouse.yml
│   ├── ISSUE_TEMPLATE/
│   ├── pull_request_template.md
│   ├── CODEOWNERS
│   └── dependabot.yml
├── backend/
│   ├── pyproject.toml, uv.lock
│   ├── alembic.ini, alembic/versions/
│   ├── src/myportfolio/
│   │   ├── domain/         pure logic: money, ledger, lots, futures, returns, tax
│   │   ├── importers/      xtb/, gpw_futures/ (IBKR later), base interface
│   │   ├── providers/      nbp_fx/, prices/ (interface + implementations)
│   │   ├── services/       use-cases (snapshot, import, refresh)
│   │   ├── db/             models, repositories, session
│   │   ├── api/            routers, schemas (Pydantic), dependencies
│   │   ├── web/            Jinja templates, HTML routes, HTMX partials
│   │   ├── observability/  logging, metrics, request-id middleware
│   │   ├── demo/           demo dataset loader (never used with real data)
│   │   ├── config.py, main.py
│   └── tests/
│       ├── unit/ integration/ golden/ perf/
│       └── fixtures/       anonymized samples + demo snapshot
├── frontend/
│   ├── tokens/             design tokens (CSS variables, source of truth)
│   ├── src/                css, js (Alpine, HTMX glue, charts), components
│   ├── static/             fonts, icons sprite, built assets
│   └── package.json        Tailwind + build only (no SPA framework unless ADR says so)
├── deploy/
│   ├── Dockerfile
│   ├── docker-compose.yml
│   └── monitoring/         prometheus.yml, grafana/ (provisioning, dashboards), loki, alloy
├── scripts/                fetch_demo_snapshot.py, seed_demo.py, backup.sh
├── docs/                   knowledge base (+ design/ with reference images)
├── data/                   gitignored: DB, raw imports
├── .env.example, .pre-commit-config.yaml, Makefile
├── CLAUDE.md, README.md, SECURITY.md, LICENSE (private/all rights reserved)
```

Rules: `domain/` imports nothing outside stdlib; `demo/` may only be imported when
`DEMO_MODE` is on; frontend tokens are the single source for colors/spacing, consumed
by both Tailwind config and chart themes.
