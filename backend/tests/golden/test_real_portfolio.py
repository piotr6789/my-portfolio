"""Golden end-to-end test: an invented xStation statement goes through the import screen, a price
refresh and the screens, and every headline figure is checked against values worked out by hand.

Hand calculation (USD account, every NBP rate 4.00, closes AAA 110, BBB 100, CCC 120):

cash (USD)   1000 - 300 - 200 - 410 + 132 + 264 + (2 - 0.3) - 0.01 + 0.05 - 0.01 - 50 - 100 + 50
             = 387.73   (the unknown "Margin call" row is reported, not booked)
positions    AAA 2 x 110 = 220, BBB 4 x 100 = 400, CCC 1 x 120 = 120      -> 740
portfolio    (740 + 387.73) x 4 = 4510.92 PLN

tax 2026     revenue (3 AAA sold at 132 = 396, DDD 50) x 4 = 1784.00
             cost    (3 AAA bought at 100 = 300, DDD 40, rebuilt) x 4 = 1360.00
             gain 424.00 -> 19% = 80.56
             dividend 2.00 x 4 = 8.00 gross, 0.30 x 4 = 1.20 withheld; 19% of 8.00 = 1.52
             -> 0.32 due
             total 80.88
"""

from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from tests.xtb_support import sheets, write_xlsx

from myportfolio.config import Settings
from myportfolio.domain.ledger import cash_balances, positions
from myportfolio.main import create_app

D = Decimal
NBSP = "\N{NO-BREAK SPACE}"
CLOSES = {"AAA": D(110), "BBB": D(100), "CCC": D(120)}
HEADERS = {"content-type": "application/x-www-form-urlencoded"}


class Closes:
    def daily_closes(self, symbol: str, start: date, end: date):  # type: ignore[no-untyped-def]
        from myportfolio.providers.base import DailyClose, PriceSeries

        days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
        return PriceSeries(symbol, tuple(DailyClose(d, CLOSES[symbol]) for d in days))


class FlatFx:
    def rates(self, currency: str, start: date, end: date) -> dict[date, Decimal]:
        return {start + timedelta(days=i): D(4) for i in range((end - start).days + 1)}


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setattr(
        "myportfolio.web.import_screen.build_sources", lambda s, h: {"twelvedata": Closes()}
    )
    monkeypatch.setattr("myportfolio.web.import_screen.build_fx_source", lambda h: FlatFx())
    (tmp_path / "imports").mkdir()
    write_xlsx(tmp_path / "imports" / "USD_11111111_2006-01-01_2026-12-03.xlsx", sheets())
    settings = Settings(data_dir=tmp_path, version="test", demo_mode=False)
    with TestClient(create_app(settings), follow_redirects=False) as app:
        app.post("/import/run", headers=HEADERS)
        app.post("/import/prices", headers=HEADERS)
        return app


def money(amount: str) -> str:
    return amount.replace(" ", NBSP) + NBSP + "zł"


def test_the_ledger_cash_and_positions_match_the_hand_calculation(client: TestClient) -> None:
    context = client.app.state.portfolio  # type: ignore[attr-defined]
    cash = cash_balances(context.entries)
    assert {(a, c.value): v for (a, c), v in cash.items()} == {("usd", "USD"): D("387.73")}
    held = {symbol: qty for (_, symbol), qty in positions(context.entries).items()}
    assert held == {"AAA.US": D(2), "BBB.US": D(4), "CCC.US": D(1)}


def test_the_dashboard_total_is_the_hand_computed_value(client: TestClient) -> None:
    html = client.get("/").text
    assert money("4 510,92") in html


def test_the_tax_estimate_matches_the_hand_calculation(client: TestClient) -> None:
    html = client.get("/accounts?view=tax").text
    for figure in ("1 784,00", "1 360,00", "424,00", "80,56", "8,00", "1,20", "0,32", "80,88"):
        assert money(figure) in html, figure
    assert "Rok 2026" in html


def test_the_unknown_operation_is_shown_for_the_owner(client: TestClient) -> None:
    assert "Margin call" in client.get("/import").text
