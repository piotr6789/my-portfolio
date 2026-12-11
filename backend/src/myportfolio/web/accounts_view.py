"""The Konta screen: accounts, dividends and fees tabs. Mostly passes engine data through;
adds labels and the dividend chart."""

from dataclasses import dataclass
from decimal import Decimal

from myportfolio.domain.ledger import AccountKind
from myportfolio.services.accounts import DividendsData
from myportfolio.web.charts import Bar, bar_chart
from myportfolio.web.dashboard_view import MONTHS, month_tips

VIEWS = (("overview", "Konta"), ("dividends", "Dywidendy"), ("fees", "Opłaty"), ("tax", "Podatek"))
KIND_LABELS = {
    AccountKind.IKE: "IKE",
    AccountKind.IKZE: "IKZE",
    AccountKind.TAXABLE: "Zwykłe",
    AccountKind.FUTURES: "Kontrakty",
}


WIDTH, HEIGHT = 960, 200  # wide card: a wide viewBox keeps the bars from growing tall


def parse_view(key: str) -> str:
    if key not in {k for k, _ in VIEWS}:
        raise KeyError(key)
    return key


@dataclass(frozen=True)
class DividendChart:
    bars: tuple[Bar, ...]
    tips: tuple[str, ...]
    months: tuple[str, ...]
    current: int
    width: int
    height: int


def dividend_chart(data: DividendsData) -> DividendChart:
    return DividendChart(
        tips=month_tips(data.by_month),
        bars=bar_chart(
            [max(value, Decimal(0)) for _, value in data.by_month],
            width=WIDTH,
            height=HEIGHT,
            gap=14,
            radius=8,
        ),
        width=WIDTH,
        height=HEIGHT,
        months=tuple(MONTHS[month.month - 1] for month, _ in data.by_month),
        current=len(data.by_month) - 1,
    )
