# 08 — Testing strategy

Goal: be able to trust every number on screen. Wrong money math is the main risk.

## Pyramid

| Level | Location | Scope | Tools |
|---|---|---|---|
| Unit | `tests/unit/` | `domain/` calculations, value objects, parsers on small inputs | pytest, hypothesis |
| Property | `tests/unit/` | Invariants (see below) | hypothesis |
| Integration | `tests/integration/` | importers → db → services; API via `TestClient`; SQLite in tmp dir | pytest, httpx |
| Providers | `tests/integration/` | HTTP providers with recorded/mocked responses | respx |
| Golden E2E | `tests/golden/` | Anonymized multi-account fixture → full snapshot, numbers verified by hand once vs XTB UI | pytest |
| UI smoke | later | Key pages render, HTMX endpoints return 200 | TestClient (Playwright optional) |

## Rules

- Tests never touch the network or the real `data/` dir.
- Fixtures: only anonymized files in `tests/fixtures/`. Prefer tiny hand-built files
  that isolate one behavior (a GBX trade, a dividend with WHT, a FX conversion).
- Time is injected (no `datetime.now()` in domain code); tests pass explicit dates.
- Floating point is forbidden; assertions compare `Decimal` exactly (or to a stated
  quantum for rounded outputs).
- Each bug fix: first a failing regression test.

## Invariants to property-test

- FIFO: splitting a sell into parts leaves total realized P/L unchanged.
- Cost basis: sum of lot costs − realized cost == open position cost.
- FX: instrument P/L + FX P/L − fees == total P/L (PLN).
- XIRR: single deposit + terminal value equals the closed-form annualized rate.
- Importer idempotency: `import(f); import(f)` == `import(f)`.
- Consolidated == Σ accounts.
- GBX↔GBP normalization round-trips.

## Coverage gates

`domain/` and `importers/` ≥ 95% lines; project ≥ 85%. Enforced in `make check`/CI
(`--cov-fail-under` per package once the structure exists).

## CI

GitHub Actions: `ruff check`, `ruff format --check`, `mypy src`, `pytest --cov`,
and `docker build` on every PR.
