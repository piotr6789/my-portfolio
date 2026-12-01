# ADR-0005: Build UI-first on a demo dataset; real data last

- Status: accepted (2026-12-01)

## Context
The owner wants the application visually and functionally finished (style, sleeve
split, charts, smoothness) before any real data is connected. Real XTB samples are not
needed yet.

## Decision
- A **demo dataset** (real tickers, closing prices from one day, synthetic accounts and
  ledger) feeds the full pipeline: ledger → engine → API → UI.
- Demo data is **ledger-shaped**, not hard-coded numbers in templates; real imports later
  write the same ledger entries.
- Demo mode is explicit (`DEMO_MODE`, visible banner); demo code never mixes with real data.
- Prices come from a legal provider snapshot where available; **GPW futures prices are
  generated** from underlying prices (no free source) and labelled demo.
- A Phase 1 gate validates the UI stack (HTMX/Alpine vs React/Vite) before screens are built.

## Consequences
Design and engine mature independently of broker formats; Phase 7 is a source swap.
Risk: demo data may hide real-format edge cases — mitigated by building importers
test-first on anonymized real samples and a hand-verified golden fixture.
