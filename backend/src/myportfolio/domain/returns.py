"""Returns: absolute gain and the money-weighted rate of return (XIRR).

XIRR is the annual rate ``r`` that makes the net present value of dated cash flows zero:
``sum(cf_i / (1 + r) ** ((d_i - d_0) / 365)) == 0``. The investor's view is used: money put in is
negative, money taken out and the terminal value are positive. The solver is a bracketed bisection
(robust, no derivative, always converges when a sign change exists) in high-precision Decimal.
When the flows do not allow a rate (no sign change, a single day, a result beyond +10^6 % per
year) the answer is ``None`` rather than a crash or a made-up number.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext

from myportfolio.domain.fx import FxRates, rate_before
from myportfolio.domain.ledger import AnyEntry, Deposit, Withdrawal

ZERO = Decimal(0)
LOWEST_RATE = Decimal("-0.999999")
HIGHEST_RATE = Decimal(1_000_000)
TOLERANCE = Decimal("1e-15")
MAX_ITERATIONS = 300


def xirr(flows: Iterable[tuple[date, Decimal]]) -> Decimal | None:
    """Annualized money-weighted return of dated flows, or ``None`` when there is none."""
    items = sorted(((day, amount) for day, amount in flows if amount != 0), key=lambda f: f[0])
    if len(items) < 2:
        return None
    if not (any(a < 0 for _, a in items) and any(a > 0 for _, a in items)):
        return None
    first = items[0][0]
    if items[-1][0] == first:
        return None

    with localcontext() as context:
        context.prec = 40
        years = [Decimal((day - first).days) / Decimal(365) for day, _ in items]
        amounts = [amount for _, amount in items]

        def npv(rate: Decimal) -> Decimal:
            log_base = (1 + rate).ln()
            return sum(
                (a * (-t * log_base).exp() for a, t in zip(amounts, years, strict=True)), ZERO
            )

        low, high = LOWEST_RATE, Decimal(1)
        f_low, f_high = npv(low), npv(high)
        while f_low * f_high > 0 and high < HIGHEST_RATE:
            high *= 10
            f_high = npv(high)
        if f_low * f_high > 0:
            return None
        for _ in range(MAX_ITERATIONS):
            middle = (low + high) / 2
            f_middle = npv(middle)
            if f_middle == 0 or (high - low) < TOLERANCE:
                return middle.quantize(TOLERANCE)
            if f_low * f_middle < 0:
                high = middle
            else:
                low, f_low = middle, f_middle
        return ((low + high) / 2).quantize(TOLERANCE)  # pragma: no cover - 300 halvings suffice


@dataclass(frozen=True)
class PeriodReturn:
    gain: Decimal  # end - start - net flows
    return_pct: Decimal


def modified_dietz(
    start_value: Decimal,
    end_value: Decimal,
    flows: Iterable[tuple[date, Decimal]],
    start: date,
    end: date,
) -> PeriodReturn | None:
    """Return over a period that excludes the effect of money moved in or out (Modified Dietz).

    ``flows`` are external contributions (deposits positive, withdrawals negative). Each flow is
    weighted by the share of the period it was invested for. ``None`` when the period has no
    length or no capital at risk."""
    days = (end - start).days
    if days <= 0:
        return None
    flow_list = [(day, amount) for day, amount in flows if start < day <= end or day == start]
    net = sum((amount for _, amount in flow_list), ZERO)
    weighted = sum(
        (amount * Decimal((end - day).days) / Decimal(days) for day, amount in flow_list), ZERO
    )
    capital = start_value + weighted
    if capital <= 0:
        return None
    gain = end_value - start_value - net
    return PeriodReturn(gain, gain / capital * 100)


@dataclass(frozen=True)
class ReturnsSummary:
    deposits_pln: Decimal
    withdrawals_pln: Decimal
    value_pln: Decimal
    xirr: Decimal | None
    flows: tuple[tuple[date, Decimal], ...]

    @property
    def gain_pln(self) -> Decimal:
        """Absolute gain: value + withdrawals - deposits."""
        return self.value_pln + self.withdrawals_pln - self.deposits_pln


def compute_returns(
    entries: Iterable[AnyEntry],
    fx: FxRates,
    as_of: date,
    value_pln: Decimal,
    account_id: str | None = None,
) -> ReturnsSummary:
    """Returns of the whole portfolio, or of one account, as of ``as_of``.

    For the whole portfolio, moves between the owner's accounts are not deposits or withdrawals;
    for one account they are. Deposits and withdrawals are converted at the last rate before
    their day, the terminal value (the caller's valuation of positions, futures result and cash)
    enters on ``as_of``."""
    deposits = withdrawals = ZERO
    flows: list[tuple[date, Decimal]] = []
    for entry in entries:
        if entry.on > as_of or (account_id is not None and entry.account_id != account_id):
            continue
        if isinstance(entry, Deposit | Withdrawal) and (
            account_id is not None or not entry.internal
        ):
            amount = entry.amount.amount * rate_before(fx, entry.amount.currency, entry.on)
            if isinstance(entry, Deposit):
                deposits += amount
                flows.append((entry.on, -amount))
            else:
                withdrawals += amount
                flows.append((entry.on, amount))
    flows.append((as_of, value_pln))
    return ReturnsSummary(deposits, withdrawals, value_pln, xirr(flows), tuple(flows))
