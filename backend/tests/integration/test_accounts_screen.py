import re
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from myportfolio.demo.ledger import IKE_YEARLY_LIMIT_PLN
from myportfolio.domain.money import Currency, Money
from myportfolio.services.accounts import build_accounts, build_dividends, build_fees
from myportfolio.web.accounts_view import VIEWS, dividend_chart, parse_view
from myportfolio.web.formatting import format_money


def pln(amount: Decimal) -> str:
    return format_money(Money(amount, Currency.PLN))


def ctx(client: TestClient):  # type: ignore[no-untyped-def]
    return client.app.state.portfolio  # type: ignore[attr-defined]


class TestOverview:
    def test_tabs_and_the_overall_summary_come_from_the_engine(
        self, demo_client: TestClient
    ) -> None:
        html = demo_client.get("/accounts").text
        data = build_accounts(ctx(demo_client), IKE_YEARLY_LIMIT_PLN)
        assert html.count('href="/accounts?view=') == 4
        assert re.search(r'href="/accounts\?view=overview" aria-current="page">Konta<', html)
        assert pln(data.total_value_pln) in html
        assert pln(data.deposits_pln) in html
        assert "roczna stopa zwrotu (XIRR)" in html

    def test_every_account_has_a_card_with_its_kind_value_and_cash(
        self, demo_client: TestClient
    ) -> None:
        html = demo_client.get("/accounts").text
        data = build_accounts(ctx(demo_client), IKE_YEARLY_LIMIT_PLN)
        assert html.count('class="card account-card"') == 5
        for account in data.accounts:
            assert account.name in html
            assert pln(account.total_value_pln) in html
        assert html.count(">Zwykłe<") == 3
        assert ">IKE<" in html
        assert ">Kontrakty<" in html

    def test_the_ike_card_shows_the_yearly_limits_with_progress(
        self, demo_client: TestClient
    ) -> None:
        html = demo_client.get("/accounts").text
        assert "Wpłaty na IKE a limit roczny" in html
        assert html.count('role="progressbar"') == 2  # 2025 and 2026
        assert "Zostało" in html
        assert "wymagają potwierdzenia" in html  # the limits are unverified configuration

    def test_other_accounts_do_not_show_ike_limits(self, demo_client: TestClient) -> None:
        html = demo_client.get("/accounts").text
        assert html.count("Wpłaty na IKE a limit roczny") == 1

    def test_gains_use_color_and_an_explicit_sign(self, demo_client: TestClient) -> None:
        html = demo_client.get("/accounts").text
        assert re.search(r"text-gain[^>]*>\+", html)


class TestDividends:
    def test_summary_chart_and_table(self, demo_client: TestClient) -> None:
        html = demo_client.get("/accounts", params={"view": "dividends"}).text
        data = build_dividends(ctx(demo_client))
        assert pln(data.net_pln) in html
        assert pln(data.withholding_pln) in html
        assert f"{data.count} wypłat" in html
        assert len(re.findall(r'<div class="row-ticker">', html)) == len(data.rows)
        assert 'aria-label="Dywidendy netto w kolejnych miesiącach"' in html
        assert "Według spółek" in html

    def test_the_chart_covers_twelve_months_in_a_wide_viewbox(
        self, demo_client: TestClient
    ) -> None:
        chart = dividend_chart(build_dividends(ctx(demo_client)))
        assert len(chart.bars) == len(chart.months) == 12
        assert chart.current == 11
        assert (chart.width, chart.height) == (960, 200)
        assert chart.months[-1] == "lis"


class TestFees:
    def test_summary_categories_and_accounts(self, demo_client: TestClient) -> None:
        html = demo_client.get("/accounts", params={"view": "fees"}).text
        data = build_fees(ctx(demo_client))
        assert pln(data.total_pln) in html
        for label in ("Prowizje", "Przewalutowania", "Inne opłaty", "Według kont"):
            assert label in html
        assert html.count("<tr>") == len(data.rows) + 1  # header + one row per account
        assert "nie z tabeli prowizji brokera" in html


class TestEdgeCases:
    def test_unknown_view_is_a_404(self, demo_client: TestClient) -> None:
        assert demo_client.get("/accounts", params={"view": "taxes"}).status_code == 404

    def test_without_data_the_page_explains_what_to_do(self, client: TestClient) -> None:
        html = client.get("/accounts").text
        assert "Brak danych do wyświetlenia" in html
        assert 'class="tabs"' not in html

    def test_view_names_are_the_known_four(self) -> None:
        assert [key for key, _ in VIEWS] == ["overview", "dividends", "fees", "tax"]
        assert parse_view("fees") == "fees"
        with pytest.raises(KeyError):
            parse_view("nope")

    def test_accounts_is_the_active_navigation_item(self, demo_client: TestClient) -> None:
        assert demo_client.get("/accounts").text.count('aria-current="page"') == 3
