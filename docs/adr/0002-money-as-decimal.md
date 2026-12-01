# ADR-0002: Decimal money with explicit currency

- Status: accepted (2026-11-30)

## Context
The app's value is correct multi-currency arithmetic (costs, FX, fees, tax).
Binary floats introduce rounding errors and silent currency mixing is a classic bug.

## Decision
- All monetary amounts, quantities and rates are `decimal.Decimal`.
- `Money(amount, currency)` is an immutable value object; operations across
  currencies raise an error.
- Rounding happens only at presentation (and where a documented tax rule demands it).
- Price units (GBX vs GBP) are explicit per instrument, normalized at the boundary.
- SQLite has no decimal type: store as TEXT (canonical string) via a SQLAlchemy
  `TypeDecorator`; never as REAL.

## Consequences
Slightly more verbose code; eliminates a whole class of money bugs; enables exact
test assertions.
