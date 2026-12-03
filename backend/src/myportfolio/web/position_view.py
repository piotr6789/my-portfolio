"""The position detail screen: the engine's detail plus a price chart."""

from dataclasses import dataclass

from myportfolio.domain.money import Money
from myportfolio.domain.portfolio import Sleeve
from myportfolio.services.position import PositionDetail
from myportfolio.web.charts import AreaGeometry, area_chart, area_series
from myportfolio.web.formatting import format_date, format_money

SLEEVE_TABS = {s.value: s.value for s in Sleeve}


@dataclass(frozen=True)
class PositionScreen:
    detail: PositionDetail
    area: AreaGeometry
    series: list[dict[str, str | float]]
    back_href: str


def build_position_screen(detail: PositionDetail) -> PositionScreen:
    geometry = area_chart([price for _, price in detail.price_history])
    series = area_series(
        geometry,
        [format_date(day) for day, _ in detail.price_history],
        [format_money(Money(price, detail.currency)) for _, price in detail.price_history],
    )
    return PositionScreen(
        detail=detail,
        area=geometry,
        series=series,
        back_href=f"/sleeves?sleeve={detail.sleeve.value}",
    )
