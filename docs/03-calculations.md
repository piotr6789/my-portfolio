# 03 — Calculations

All math uses `Decimal`. Rounding only at the presentation edge unless a rule below
says otherwise. Confidence tags: **[verified]** confirmed by source/test,
**[unverified]** from memory/secondary sources — confirm before relying on it.

## 1. Currency handling

- Native amounts stay in native currency; PLN values derived via NBP rates.
- NBP table A (average rates), `https://api.nbp.pl/api/exchangerates/rates/a/{code}/{date}/`.
  No rate on weekends/holidays → use the **last published rate before the date**.
- For tax (PIT-38): rate of the **last business day preceding** the income/cost
  date. **[unverified]** — confirm exact legal wording before tax features ship.
- For *economic* cost basis and display, use the same rule for consistency.

## 2. Price units

Instrument has `price_unit`. GBX → divide by 100 to get GBP. Normalization happens
once at the provider/importer boundary. Property test: normalize∘denormalize = identity.

## 3. Cost basis and P/L

Per lot: `cost_native = qty * price + commission` (buy commission increases cost).
`cost_pln = cost_native * fx(trade_date)` (for PLN instruments fx = 1).

Unrealized P/L split for a lot, in PLN:
- `instrument_pl_pln = (price_now - price_buy) * qty * fx_buy`  (price effect at buy-date FX)
- `fx_pl_pln = price_now * qty * (fx_now - fx_buy)`            (currency effect)
- `fees_pln` shown separately and deducted for net.
- Identity (tested): `instrument_pl + fx_pl - fees == value_now_pln - cost_pln`
  (with `cost_pln` including fees; adjust the identity in code to match definition).

Realized P/L: FIFO lot consumption on sells, same split, sell commission deducted.
Per consumed lot: `instrument = (sell - buy) * qty * fx_buy`, `fx = sell * qty * (fx_sell - fx_buy)`,
`fees = buy_commission_share * fx_buy + sell_commission_share * fx_sell`, and
`total = proceeds_pln - cost_pln = instrument + fx - fees`.

**Implemented** in `domain/lots.py` and `domain/fx.py`. Both buys and sells use the last NBP rate
strictly *before* the transaction day; valuation uses the last rate on or before the valuation day.
Commissions shared between lots are allocated pro rata at 10 decimal places, which keeps every figure
finite so the identity and the conservation of commissions hold exactly (property-tested).

### Valuation (`domain/portfolio.py`)

`value_portfolio(entries, accounts, instruments, prices, fx, as_of)` replays the ledger up to `as_of`
and returns positions (quantity, average cost, price, value, cost, instrument/FX/fee split, weight),
cash per account and currency, a realized summary, and totals by sleeve and by account. Positions are
valued at the last price on or before `as_of` and the last FX rate on or before `as_of`. Invariants
(tested): consolidated value equals the sum of the accounts, sleeves partition the positions, and every
position satisfies `unrealized = instrument + fx - fees`. On the demo ledger the engine is cross-checked
against an independent quantity x price x rate computation.

### Futures (`domain/futures.py`)

A futures position has no cost basis. Its contribution to equity is the unrealized result
`(price - entry) * contracts * multiplier` converted to PLN; the notional (`price * contracts * multiplier`)
and the estimated margin (notional x a margin rate, **[unverified]** default 10%) are exposure figures,
reported separately and never added to value. Contracts close first-in-first-out; realized result per
closed part is `(exit - entry) * contracts * multiplier * fx_close`, with the opening commission shared pro
rata. The Contracts sleeve's value is therefore the sum of the unrealized results. Daily variation-margin
settlement is not modelled yet (the demo only opens contracts).

## 4. Fees

Source of truth = fees in the export (commission column / Fee operations / FX
conversion rows). Never recompute from a published fee schedule.
Report per account: commissions, FX-conversion cost, other fees, total, and as % of
invested capital.
XTB schedule facts (commission %, minimums, FX spread, free monthly turnover) are
**[unverified]** — keep as optional config for *forecasting only*.

## 5. Returns

- **Absolute gain** = value + withdrawals − deposits (per account and total, PLN).
- **XIRR** (money-weighted): cash flows = deposits (negative), withdrawals (positive),
  terminal value (positive) in PLN, dated. **Implemented** (`domain/returns.py`) as a bracketed bisection
  in 40-digit Decimal; it returns `None` (never a crash or a made-up number) when there is no sign change,
  only one day, or the rate is outside -99.9999% to +10^6 % per year. Verified against the closed form
  for one deposit, against the XIRR example in Microsoft's documentation (0.373362535), and by scale and
  order invariance.
- **TWR** (time-weighted): chain sub-period returns between external cash flows
  using daily valuations; requires historical prices — available only once price
  history exists, so it ships after XIRR.
- Show native-currency return and PLN return separately (FX effect).
- **Headline percentage on the value card** (owner's decision 2026-12-11): the period's result over the
  money put to work, `gain / (starting value + deposits - withdrawals)`; over the whole period that is the
  result over the money paid in. The two returns below are behind switches, off by default, because the
  money-weighted period figure was easy to misread as the share of money lost. The switches appear only
  for periods of three months (90 days) or more (owner's decision 2026-12-11).
- **Dashboard returns, as FundStat defines them** (owner's decision 2026-12-11; `domain/performance.py`;
  FundStat's definitions from fundstat.pl/pl/docs/calculations, read 2026-12-11):
  - *Zwrot inwestora* = money-weighted (XIRR of starting value, dated deposits/withdrawals and end value);
    the period figure is `(1 + annual) ^ (days / 365) - 1`.
  - *Wynik portfela* = time-weighted: cut at every deposit and withdrawal, the pieces multiplied. A deposit
    works from the start of its day, a withdrawal leaves at its end (our choice: FundStat does not say).
  - The annual figure is shown only for periods of a year or more (TWR annualized geometrically).
  - Amount in zł: value - starting value - net money in.
- **Comparison with indices**: the portfolio's time-weighted line next to the plain change of each index,
  converted into the viewing currency at each day's rate. S&P 500 is a price index (no dividends),
  WIG a total return index. An index whose prices do not cover the whole period is not drawn.

### Period returns on the dashboard (`domain/returns.py`, `services/dashboard.py`)

The headline change and return for a period (1D, 1W, 1M, 3M, 1Y) use the **Modified Dietz** method so that
money deposited or withdrawn never looks like a gain: `gain = end - start - net flows`, `return = gain /
(start + sum(flow * (days left / period days)))`. A holding's row is described below; a sleeve's pill is its result since purchase
relative to cost (futures have no cost basis and show a dash). The value history is the engine's valuation
of the whole ledger on each sampled day.

### Result per holding (`domain/holding_results.py`)

The holdings list has its own period switch (default: the whole period). For each instrument held today,
across all accounts: `gain = value at end - value at start - purchases (with commissions) + sales (net of
commissions) + net dividends`, each flow at the rate of its day. Percentage = `gain / (value at start +
purchases)`. Shares received for free count wholly as gain. Futures show the amount only.

## 6. Dividends

Record gross, withholding tax, net per payment (and currency). PLN value at the
payment-date NBP rate. Yield on cost = trailing-12M gross dividends / cost basis.
WHT rates (e.g. US 15% with valid W-8BEN, 30% otherwise; Poland additionally taxes
the difference up to 19% on taxable accounts) are **[unverified]** — derive amounts
from the export, treat statutory rates as tests-only reference until verified.
Inside IKE no Polish top-up tax applies **[unverified]**.

**Implemented** in `domain/income.py`: `dividend_summary` (gross, withholding and net in PLN at the rate
before the payment day, per symbol and per month, trailing-12-month gross and yield on cost) and
`fee_summary` (commissions, FX conversion fees and other fees, per account, as a percentage of invested
capital). Amounts come from the ledger; statutory rates are not applied.

## 7. IKE

- Track contributions per calendar year vs the yearly limit (limit is a dated config
  value; **[unverified]** current number — set from an official source).
- **Implemented** (`ike_contributions`): deposits per calendar year against configured limits, with the
  remaining headroom and an `exceeded` flag. Limits are configuration (**[unverified]** in the demo).
- No capital-gains tax estimate inside IKE. Payout tax conditions (age/5-year rule)
  are out of scope; show a neutral note only.

## 8. Tax estimate (taxable accounts only, PIT-38)

- Method: FIFO per instrument per account; revenue and costs converted to PLN with
  the NBP rate of the day before each transaction **[unverified rule — verify]**.
- Costs include commissions; netting gains and losses within the year; 19% rate.
- Foreign dividend tax credit (WHT paid vs 19%) is an **estimate** only.
- Implemented in `domain/tax.py` (tab *Podatek* on Konta, always in PLN): per year, net gains/losses of
  taxable accounts at 19%, foreign dividends 19% minus tax withheld (credit capped at 19%); losses are
  not carried over between years (**unverified**).
- Output is labelled "estimate for self-control, not tax advice". Never auto-file.
- Futures have their own treatment (daily settlement, no cost-basis lots) — specify when
  that sleeve is built; confirm tax rules separately.

## 9. Test oracle approach

For each formula: (1) hand-computed example in the test docstring, (2) property
tests (e.g. Hypothesis: split a lot sale into two sells → same total realized P/L;
XIRR of a single deposit and terminal value equals the closed-form annual rate),
(3) a golden end-to-end fixture portfolio whose expected numbers are cross-checked
by hand once against the XTB UI (see `08-testing-strategy.md`).

## Current exchange rate for today's value

- Holdings and cash **on the valuation day** are converted at the current rate (Twelve Data `/price`,
  e.g. `USD/PLN`; verified on the free plan 2026-12-11), refreshed with the quotes. Without a current rate,
  or with one older than the last NBP table, the NBP rate is used.
- Everything else stays on NBP table A: cost basis, realized results, dividends, tax, IKE contributions and
  the value history before the valuation day.
- Current rates are stored apart from the NBP table (`meta`, key `fx_live:<currency>`).

## Rate actually paid (IKE, IKZE)

On IKE/IKZE the broker exchanges PLN for each foreign trade, and the statement carries that exchange. The
lot's rate is then PLN paid (or received) divided by the trade value, so cost and proceeds equal the money
that moved, the broker's conversion margin included (it shows inside the FX effect, not as a fee). Taxable
accounts keep the NBP rate of the previous day, because the tax estimate needs it. Foreign-currency accounts
have no exchange per trade, so they use the NBP rate too; the FX change since purchase is in their result.

## Result of a sleeve since the start (`domain/lifetime.py`)

Unrealized result of open positions + every realized result (net of commissions) + net dividends. The
percentage is the result over the money put into the sleeve, `value now - result` (purchases less sales and
dividends), so money that bought something again after a sale counts once, as on the value card. It is empty
when as much or more has been taken out than put in, and for futures. Account fees and interest belong to no
sleeve.

On the dashboard the sleeve cards follow the period of the value card: the sum of the per-instrument period
results (`domain/holding_results.py`) of every instrument of the sleeve, sold ones included. The percentage
uses the same `value - result` (starting value plus purchases less sales and dividends). "Whole period" shows
the lifetime figure above.

## Viewing in USD or EUR

The whole portfolio is computed in the chosen currency, not converted at the end: each purchase, sale,
payment, deposit and past valuation uses the rates of its own day (cross rate through PLN, `InCurrency`).
So returns differ between currencies: in PLN they include the exchange rate's moves, in USD a US stock's
result is its price alone. The tax estimate and IKE contribution limits stay in PLN.

## Moves between own accounts, and the whole-period return

A deposit or withdrawal marked `internal` is money moved between the owner's accounts. It counts for the
single account, not for the whole portfolio (totals, XIRR, period returns).

The "whole period" return is the result divided by the money paid in from outside less what was taken out.
Shorter periods keep Modified Dietz, which weighs each payment by how long it was invested.

## Result of a holding (`domain/holding_results.py`)

The list of holdings and the donut tips count the current position only: everything since the instrument was
last bought after a complete sale (quantity summed over accounts), including partial sales and net dividends
since then. The percentage is `result / (value now - result)`, as for sleeves. Sleeve cards keep the whole
history, sold positions included.

## Comparison chart in money

Net capital is deposits less withdrawals from outside (moves between own accounts excluded); in a shorter
period it starts from the portfolio's value on the first day. An index line answers "what would the same
money be worth there": the starting value buys the index on the first day and every later payment buys or
sells it at that day's level, in the viewing currency.
