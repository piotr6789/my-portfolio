# 05 — XTB import

**Status: format not yet known.** The xStation export layout has changed over time;
do not guess columns. This doc is filled in once the owner provides samples.

## Inputs expected

Per account (IKE, PLN, EUR, USD), from xStation:
- **Cash Operations** (deposits, trades' cash effects, dividends, taxes, fees, FX) — the
  primary ledger source.
- **Closed Positions** (realized trades, cross-check).
- **Open Positions** (current holdings; may include a market price — verify).

File type (CSV vs XLSX) unknown → importer layer supports both via a reader
abstraction (`openpyxl` for XLSX, `csv` for CSV).

## Workflow to add the importer

1. Owner drops a sample into `data/imports/` (not committed).
2. Create an anonymized copy in `tests/fixtures/xtb/` (strip account numbers/names).
3. Write the parser test-first against the fixture; document the columns below.
4. Map each XTB operation type to a ledger entry (`02-domain-model.md` §5).
5. Any unrecognized operation type → `ImportIssue` shown in UI; never dropped.

## To be documented (fill from real files)

- [ ] Column names and order per file type, header position, date formats, decimal
      separator, encoding, locale (PL vs EN export).
- [ ] Operation type catalogue (buy/sell, deposit, withdrawal, dividend, WHT, fee,
      FX conversion, interest, CFD swap, corporate actions, IKE specifics).
- [ ] Which fields give commission, FX rate used by XTB, and trade ID (idempotency key).
- [ ] How CFD positions appear (for the Contracts sleeve).
- [ ] How GBX instruments (Rolls-Royce) and EUR instruments (BESI) are represented.
- [ ] Whether Open Positions export includes market price + timestamp.
- [ ] Account-level currency semantics for EUR/USD accounts (do USD stocks bought in the
      PLN account auto-convert? where is that fee booked?).

## Idempotency

Natural key priority: XTB position/transaction ID if present → else deterministic hash
of (account, timestamp, type, instrument, amount, comment). Unique index in DB.
Re-import must be a no-op; test it.

## Import log

Each import stores: file name, SHA-256, account, imported_at, counts
(new / duplicate / issue). Visible in the UI.
