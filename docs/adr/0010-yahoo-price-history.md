# ADR-0010: Yahoo Finance as an opt-in source of price history

Date: 2026-12-11. Status: accepted (owner's decision).

## Context

Charts and period returns need closes for every instrument from its first purchase. The free plans in use
cannot deliver that: EODHD allows 20 calls a day and about a year of history, Twelve Data's free plan covers
US listings only. Paid plans are not wanted.

## Decision

Use Yahoo Finance's chart endpoint to fill **missing historical days only**, switched on explicitly with
`MYPORTFOLIO_YAHOO_HISTORY=true` (off by default, as ADR-0004 required). Daily prices and quotes keep coming
from the official providers.

## Consequences

- The API is unofficial and Yahoo's terms do not allow automated access; it may stop working at any time.
  The app then keeps what it has stored and estimates the rest, as before.
- Only exchange symbols leave the machine.
- A series is accepted only if its currency matches the instrument and its closes agree with the prices
  actually traded at; split adjustment is undone, because the ledger holds the quantities of the day.
