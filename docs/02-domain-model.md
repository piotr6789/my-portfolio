# 02 — Domain model

## 1. Glossary (PL ↔ EN)

| PL | EN | Notes |
|---|---|---|
| IKE | IKE (Individual Retirement Account) | Tax-advantaged PL account, yearly contribution limit |
| konto walutowe | currency account (EUR/USD) | XTB sub-account held in a foreign currency |
| prowizja | commission | Per-trade fee |
| przewalutowanie | FX conversion | Has a fee/spread |
| podatek u źródła | withholding tax (WHT) | On foreign dividends |
| podatek Belki | 19% capital gains tax | Not applied inside IKE |
| PIT-38 | annual capital-gains tax return | We only *estimate* |
| koszt nabycia | cost basis | |
| portfel Core / Satellite / Kontrakty | Core / Satellite / Contracts sleeves | |
| GBX | pence (1/100 GBP) | London quotes |

## 2. Accounts

`Account`: `id`, `broker` (`xtb` | `ibkr`), `name`, `type` (`ike` | `taxable`),
`base_currency` (PLN/EUR/USD), `external_id` (nullable, broker's account number —
stored locally only), `opened_on`.

Account kinds in scope: IKE (PLN), taxable PLN, taxable EUR, taxable USD, and a futures account
(exact set per broker is configuration, not code).

An account holds **cash balances per currency** (derived from ledger).

## 3. Instruments

`Instrument`: `id`, `name`, `isin` (nullable), `kind` (`stock` | `etf` | `future` | `other`),
`currency` (trading currency), `price_unit` (`major` | `minor` e.g. GBX),
`exchange`, `country`, `sleeve` (default derived from `kind`, overridable),
`symbols`: map of `{broker_symbol, provider_symbol per provider}`.

Symbol mapping table is first-class (XTB `AAPL.US`, `PKN.PL`; EODHD `.WAR`, etc.).
Unmapped instruments appear in a "needs attention" list.

## 4. Sleeves (portfolios)

| Sleeve | Meaning | Default rule |
|---|---|---|
| **Core** | Long-term ETFs | `kind == etf` |
| **Satellite** | Single stocks | `kind == stock` |
| **Crypto** | Listed crypto exposure: crypto companies (e.g. miners, exchanges, treasury companies) and spot crypto ETFs, traded on regular exchanges (no coins, no wallets) | never a default: the owner ticks "Crypto" on the Instruments screen |
| **Contracts** | Futures (GPW stock and index futures) | `kind == future` |

A position belongs to exactly one sleeve (instrument-level assignment, override
possible). Same instrument bought in different accounts is one instrument, separate
*holdings* per account, aggregated for the consolidated view.
Contracts are **futures, not CFDs** (confirmed). Typical GPW stock-future series naming is `F` +
underlying + month letter + year (**unverified**; confirm against the exchange list). Contract specs (multiplier, tick size, expiry
months, margin) are **unverified** until checked against official GPW/broker data.

## 5. Ledger entries (source of truth)

Immutable, normalized, each with `account_id`, `occurred_at`, `source_file`,
`source_row`, `natural_key`:

- `Deposit` / `Withdrawal` (cash in/out of the broker account; for IKE: contribution)
- `Buy` / `Sell` (instrument, quantity, price, currency, commission, broker trade id)
- `Dividend` (instrument, gross, currency; `WithholdingTax` linked entry)
- `Fee` (commission not tied to a trade, custody, inactivity…)
- `FxConversion` (from/to amount+currency, fee) — account-internal currency exchange
- `Interest` (on cash, if any)
- `CorporateAction` (split, merger, spin-off — manual/assisted handling)
- Futures entries (Contracts sleeve): `FutureOpen` / `FutureClose` / `VariationMargin`
  (daily mark-to-market settlement), `MarginDeposit`, expiry/roll handling. Instrument
  carries `multiplier`, `tick_size`, `expiry`. Which broker/export carries them is TBD (Phase 7).

Derived (never stored as truth): positions, lots, average cost, balances, returns.

> **Implemented** in `backend/src/myportfolio/domain/ledger.py`: `Deposit`, `Withdrawal`, `FxConversion`,
> `Buy`, `Sell`, `Dividend`, `Fee`, `FutureTrade`, plus `cash_balances`, `first_negative_balance` and
> `positions` replays. Prices are in the major currency unit (GBP, not pence). `FxConversion.sold` is debited
> in full and includes its fee. The synthetic demo ledger (`demo/ledger.py`) exercises all of them.

## 6. Lots and cost basis

Each `Buy` creates a **lot** `(instrument, account, qty, unit_cost_native,
commission, fx_rate_to_PLN at trade date)`. Sells consume lots **FIFO** (the rule
Polish tax uses). Average-cost views are derived for display.

## 7. Prices and FX

- `PricePoint(instrument_id, price, currency, price_unit, as_of, source)`.
- `FxRate(currency, date, rate_to_pln, table, source='NBP')`.
- Valuation uses the latest `PricePoint` per instrument; the UI always shows `as_of`.

## 8. Invariants (must be covered by tests)

- No negative quantity after replaying the ledger (flag as import error otherwise).
- Sum of lot quantities == position quantity.
- Cash balance per account/currency == replay of ledger cash effects.
- Re-importing the same file yields identical ledger (idempotency).
- Consolidated total == sum of account totals (in PLN, same FX date).
