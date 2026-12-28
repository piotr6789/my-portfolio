# 05 — XTB import

Status: the **reader, parser and mapper to ledger entries are done** (`backend/src/myportfolio/importers/xtb/`); persistence,
prices and the import screen come next. Format facts below are **verified** against real
xStation statements (December 2026, English locale) unless marked otherwise. No real data is quoted
here: examples are invented.

## Inputs

One **XLSX per account/product**, downloaded from xStation as a zip (e.g. a PLN account and its IKE
product arrive as separate workbooks; an empty product still yields a valid workbook). Each workbook has
three sheets, each starting with metadata rows (`Account number`, title, `Date from (UTC)`, `Date to (UTC)`):

| Sheet | Header row starts with | Used for |
|---|---|---|
| `Cash Operations` | `Type` | the primary ledger source (every cash movement) |
| `Closed Positions` | `Instrument` | realized trades; cross-check and fallback |
| `Open Positions` | `Product` | current holdings and quantities; cross-check |

Columns are located **by header name**, never by position. Dates and times are **Excel serial days in
UTC** (e.g. `46359.52`). Numbers are plain decimals with a dot; some IDs arrive as `2.87E9`.
Cells with no value are absent. The `Cash Operations` sheet ends with a `Total` row and
`Closed Positions` with a `Profit/loss` summary row; both are skipped.

## Cash Operations

Columns: `Type, Instrument, Ticker, Category, Time, Amount, ID, Comment, Product, Position ID`.
`Amount` is signed and in the **account currency**. `ID` is unique per operation (idempotency key,
together with the account). Operation types seen:

| Type | Meaning | Comment shape |
|---|---|---|
| `Deposit` | funds in from a bank / card | provider text |
| `IKE deposit` | transfer between the main account and its IKE (in on one side, out on the other) | `Transfer in/out operation on account with id N` |
| `Withdrawal` | funds out | provider text |
| `Transfer` | conversion between the owner's own currency accounts | `Currency conversion, USD to PLN from TA: A to: B, Exchange rate:R` |
| `Stock purchase` / `Stock sell` (newer exports: `Stocks/ETF sale`, read as `Stock sell`) | cash leg of opening / closing a position (also for ETFs) | `OPEN BUY [TICKER] qty[/total] @ price` and `CLOSE BUY ...` |
| `Dividend` | gross dividend in the account currency | `TICKER CUR amount/ SHR` |
| `Withholding tax` | tax withheld at source, negative, its own row | `TICKER CUR WHT 15%` |
| `SEC fee` | small US regulatory fee on sales | `Sec Fee adj TICKER yyyymmdd` |
| `Free funds interest` / `... tax` | interest on idle cash and the tax on it | `Free-funds Interest yyyy-mm` |

Anything else is reported as an issue and kept (never dropped).

Trade comments: `qty` is the amount filled in *this* operation; `/total` appears when a position is
filled or closed in parts (one `Position ID`, several rows), and `price` is per unit in the
**instrument's quotation currency**, while `Amount` is already converted to the account currency.

## Facts that shape the importer

- **Commission is 0** in the sampled statements; the trade comment carries no fee. The real FX cost
  is hidden in the conversion XTB applies (below).
- **Implicit FX on foreign instruments** (verified): an account whose currency differs from the
  instrument's (e.g. a PLN IKE buying a EUR or USD stock) is debited the converted amount at XTB's rate
  inside the trade row. The rate is `|Amount| / (qty × price)`; there is no separate conversion row.
  The mapping to ledger entries must therefore add an explicit `FxConversion` per trade. The
  spread against the NBP rate is the FX cost and is derived later from NBP data (unverified until
  the NBP provider is wired in).
- **Instrument currency comes from the ticker suffix** (`.PL` PLN, `.US` USD, `.DE`/`.NL` EUR, `.UK`
  London). The suffix table is configuration; an unknown suffix is an issue. London (`.UK`) prices
  must use an explicit price unit (pence vs pounds) — **unverified**, to confirm with a London
  position's price vs `Amount`.
- **Categories**: `STOCK`, `ETF`, `ETN`, `ETC` (the domain `kind` set needs ETN/ETC).
- **A position can be missing its purchase**: a `Closed Positions` row whose `Position ID` has no
  opening `Stock purchase` in `Cash Operations` (verified once). The purchase can be rebuilt from
  `Closed Positions` (volume, open price, open time) and shown as a warning.
- **Splits are not operations** (verified once): after a 2:1 split the held quantity doubles with no cash
  row; the only traces are `Open Positions` showing more than the operations explain and a dividend per
  share that halves. The reconciliation reports the difference; the owner must confirm a split
  adjustment (a ledger entry for corporate actions is needed).
- Each `Closed Positions` row is one (partial) close; summing volumes by `Position ID` equals the quantity
  sold in `Cash Operations` (verified exactly on all accounts).
- `Open Positions` lists an aggregated line per instrument (total volume) followed by per-position lines
  whose second column is the numeric `Position ID`; only the aggregate lines are read. It has **no
  market price** (`Current price` is empty): prices come from providers.
- `Closed Positions` also carries XTB's conversion rates at open and close
  (`Open/Close Conversion Rate`) — a cross-check for the implied FX rate.
- No futures/contracts statement has been seen yet (**unverified**); do not assume its layout.

## Mapping to ledger entries (`importers/xtb/mapper.py`)

Verified against the owner's four statements: the rebuilt cash equals the statement's `Total` to within
cent rounding on every account.

- The account comes from the **file name prefix** (`PLN_`, `EUR_`, `USD_`, `IKE_`, `IKZE_`), so account
  numbers are never stored; entry keys are `<account id>:<operation ID>`.
- `Deposit`, `IKE deposit`, `Transfer` and `Withdrawal` become deposits/withdrawals by the sign of the
  amount. Transfers between the owner's own accounts therefore count as external flows per account and
  roughly net out in the consolidated view (up to the FX spread).
- A trade in the account's currency is a `Buy`/`Sell`; any cash above the gross (more than a cent) is
  its commission. A trade in another currency adds an `FxConversion` with **no fee** (the spread is inside
  the rate): before a purchase, after a sale.
- `Dividend` takes the `Withholding tax` row of the same ticker and day. Rows named `corr ... from <day>`
  reverse an earlier dividend or tax row (verified for an ADR whose tax was corrected): the pair is
  cancelled. A correction without an original, or a tax without a dividend, is reported.
- `SEC fee` and the tax on interest are fees; `Free funds interest` is a new `Interest` entry.
- Missing purchases are rebuilt from Closed Positions (same-currency only). A position opened at a
  price of 0.001 is a promotional free share, not an error.
- Splits are inferred (new `StockSplit` entry, always with an issue to confirm): the open quantity exceeds
  the operations by `held * (k - 1)` for a clean `k` and the price falls to about `1/k` between two
  trades. Otherwise only the reconciliation issue remains.
- Instrument currency follows the ticker suffix: `PL` PLN, `US` USD, `DE`/`NL` EUR, **`UK` USD** (verified:
  the London-listed ETFs are quoted in dollars, a EUR account pays the EUR/USD rate, a USD account 1:1).
  ETF, ETC and ETN all map to the `etf` kind (Core by default).
- **London is not always USD** (verified): some shares are quoted in pence. The statement does not name the
  currency, so for every London listing the quote provider is asked once (`services/listing_currency.py`,
  needs `YAHOO_HISTORY`). `GBp` sets currency GBP and price unit `minor`; NBP GBP rates are stored and the
  statements in `data/imports` are read again, which rewrites the trades already stored. The answer is kept
  in `meta` (`listing:<ticker>`). Without the provider the suffix guess (USD) stays.
- Cash may dip slightly below zero within a day in the statement itself (late-booked deposits); only a
  shortfall above 1 unit at a day's end is an issue.

## Reconciliation (`importers/xtb/reconcile.py`)

Run on every parse; produces issues, never silent fixes:
1. a closed position without an opening purchase;
2. a position's sold quantity differing from its closed volume;
3. per ticker, `Open Positions` volume differing from the quantity implied by the operations.

## Workflow

1. The owner drops the zips into `data/` (gitignored). **Never commit them.**
2. Fixtures for tests are **hand-invented text** in `backend/tests/fixtures/xtb/` (JSON rows in the
   xStation layout); real files are never copied there.
3. Unrecognised operations become issues shown as "needs attention".

## Idempotency

Natural key: `(account number, Cash Operations ID)`. Re-importing a statement (or an overlapping later
one) creates no duplicates; the position-level rows use `Position ID`.

## Still to document

- [ ] A statement with futures.
- [ ] How dividends in a foreign currency are booked on an account in another currency (amount is in
      the account currency in the samples; the original currency is only in the comment).
- [ ] Corporate actions beyond splits (spin-offs, mergers, ticker changes).

## Confirming warnings and spin-offs (verified on the owner's statements)

- A purchase missing from Cash Operations can be a **spin-off** (shares of a new company credited with
  no cash movement). The importer rebuilds it from Closed Positions at XTB's open price as a `Receipt` entry (a lot with a
  cost, but no cash movement: the statement's cash already excludes it). That price is
  not necessarily the tax cost: Polish demerger rules split the old cost between both companies, so
  check it before relying on tax estimates for such a position.
- Cash may be negative in the statement itself (seen once for months on one account); the importer
  reports it and does not alter amounts.
- To stop showing a warning you have checked, put a distinguishing piece of its text on a line in
  `data/imports/confirmed.txt` (lines starting with `#` are comments). The file stays local.

## Moves between own accounts (verified on real statements, 2026-12-11)

`Transfer` operations (comment "Currency conversion, X to Y from TA ...") and `IKE deposit` operations whose
comment starts with "Transfer in/out operation" move money between accounts of one client. They are imported
as deposits and withdrawals with `internal` set. Importing again adds the mark to rows stored without it.
`Withdrawal` operations are money leaving XTB (to a bank account or card).
