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

## Addendum (2026-12-11): index levels for the comparison chart

- S&P 500 (`^GSPC`) comes from Yahoo under the same switch, asked about hourly (**verified**: full daily
  history).
- WIG: Yahoo returns only the current value (**verified**), bankier.pl's history ended in January 2026 and
  stooq requires a browser check, so it is asked from EODHD as `WIG.INDX` (**verified** 2026-12-11: served on the free plan, about a year of history), once per calendar
  day, within the same 19-call budget as the prices.
- Levels live in their own table (`benchmark_points`), not among the owner's instruments.
- Older WIG levels, which EODHD's free plan does not reach, come from bankier.pl's chart endpoint, once,
  under the same switch (**verified** 2026-12-11: daily closes up to 2026-01-02, within 0.01% of EODHD on the
  overlapping days). It is unofficial; a series that disagrees with the stored levels by more than 1% is
  rejected.
- Schedule (owner's wish, 2026-12-11): WIG is asked after each GPW session (17:45 Warsaw), not once per
  calendar day, with one retry three hours later if EODHD has not published the level yet (publication time
  **unverified**).
