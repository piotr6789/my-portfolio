# 10 — Roadmap

Tick boxes in the PR that completes the item.

## M0 — Foundation
- [x] Private repo, git workflow, `CLAUDE.md`, docs
- [ ] Project skeleton: uv, FastAPI app factory, `/health`, pytest, ruff, mypy
- [ ] Dockerfile + docker-compose + Makefile
- [ ] CI (GitHub Actions)
- [ ] Core value types: `Currency`, `Money`, quantities (+ property tests)

## M1 — Ledger and XTB import
- [ ] Owner provides anonymized XTB samples (blocker)
- [ ] DB schema + Alembic: accounts, instruments, ledger entries, import log
- [ ] XTB Cash Operations parser (+ fixtures, idempotency, issue reporting)
- [ ] XTB Open/Closed Positions parsers (cross-check)
- [ ] Import UI + issues list

## M2 — FX and valuation
- [ ] NBP FX provider with DB cache
- [ ] Price provider interface, manual + open-positions-export providers
- [ ] Lots + FIFO + cost basis in PLN, P/L split (instrument vs FX)
- [ ] Position valuation, cash balances, consolidated snapshot service

## M3 — Dashboard and sleeves
- [ ] Tailwind + ECharts setup, base layout, light/dark
- [ ] Dashboard, sleeve views, account views, position detail
- [ ] Instrument mapping editor (symbols, sleeve, price unit)

## M4 — Returns, dividends, fees
- [ ] Dividends with WHT, fees report
- [ ] XIRR; value-over-time (needs price history)
- [ ] TWR (+ optional benchmark)
- [ ] IKE contribution tracking vs yearly limit

## M5 — Automatic prices
- [ ] Coverage test of Twelve Data / EODHD on the owner's tickers → ADR
- [ ] HTTP price provider(s) with rate-limit budget, cache, stale warnings
- [ ] GBX handling verified with Rolls-Royce

## M6 — Contracts sleeve and tax estimate
- [ ] Confirm what "contracts" are; model (CFD margin, swaps, leverage)
- [ ] PIT-38 estimate for taxable accounts (FIFO, NBP rates), with disclaimers

## M7 — IBKR
- [ ] ADR: export vs API; importer; prices from IBKR

## M8 — Mobile
- [ ] PWA polish (manifest, offline shell)
- [ ] Decide on native (Flutter / React Native) based on real need
