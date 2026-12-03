import re
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from myportfolio.config import Settings
from myportfolio.domain.money import Currency
from myportfolio.main import create_app
from myportfolio.web.display import (
    Display,
    from_pln,
    parse_currency,
    safe_next,
    set_display,
)

USD_AMOUNT = "\\d[\\d\\s\N{NO-BREAK SPACE}]*,\\d+\N{NO-BREAK SPACE}USD"


TAX_TOTAL = "Razem do zapłaty.*?(\\d[\\d\\s\N{NO-BREAK SPACE}]*,\\d\\d\N{NO-BREAK SPACE}zł)"


def make(tmp_path: Path) -> TestClient:
    settings = Settings(data_dir=tmp_path, version="test", demo_mode=True, demo_latency_ms=0)
    return TestClient(create_app(settings), follow_redirects=False)


def total(html: str) -> str:
    match = re.search(r'class="stat-value num"[^>]*>([^<]+)<', html)
    assert match, "no total on the page"
    return match.group(1).strip()


def choose(client: TestClient, currency: str, back: str = "/") -> None:
    response = client.get("/display", params={"currency": currency, "next": back})
    assert response.status_code == 303


class TestSwitch:
    def test_pln_is_the_default_and_every_choice_is_offered(self, tmp_path: Path) -> None:
        with make(tmp_path) as client:
            html = client.get("/").text
            assert "zł" in total(html)
            assert html.count('class="display-switch"') == 2  # sidebar and top bar
            for code in ("PLN", "USD", "EUR"):
                assert f"/display?currency={code}" in html
            assert 'aria-current="true"' in html

    @pytest.mark.parametrize(("code", "symbol"), [("USD", "USD"), ("EUR", "€")])
    def test_values_are_shown_in_the_chosen_currency(
        self, tmp_path: Path, code: str, symbol: str
    ) -> None:
        with make(tmp_path) as client:
            pln = total(client.get("/").text)
            choose(client, code)
            converted = client.get("/").text
            assert symbol in total(converted)
            assert "zł" not in total(converted)
            assert total(converted) != pln
            choose(client, "PLN")
            assert total(client.get("/").text) == pln

    def test_the_conversion_uses_the_current_nbp_rate(self, tmp_path: Path) -> None:
        with make(tmp_path) as client:
            pln = Decimal(re.sub(r"[^\d,]", "", total(client.get("/").text)).replace(",", "."))
            choose(client, "USD")
            usd = Decimal(re.sub(r"[^\d,]", "", total(client.get("/").text)).replace(",", "."))
            context = client.app.state.portfolio  # type: ignore[attr-defined]
            rate = context.fx.rate_on_or_before(Currency.USD, context.as_of)
            assert abs(usd - pln / rate) < Decimal("0.02")

    def test_every_screen_renders_in_every_currency(self, tmp_path: Path) -> None:
        with make(tmp_path) as client:
            for code in ("USD", "EUR"):
                choose(client, code)
                for path in (
                    "/",
                    "/sleeves",
                    "/sleeves?sleeve=crypto",
                    "/accounts",
                    "/accounts?view=dividends",
                    "/accounts?view=fees",
                    "/positions/usd/AAPL",
                    "/settings",
                    "/partials/dashboard?period=1Y",
                ):
                    assert client.get(path).status_code == 200, (code, path)

    def test_the_cached_dashboard_does_not_leak_between_currencies(self, tmp_path: Path) -> None:
        with make(tmp_path) as client:
            first = total(client.get("/").text)
            choose(client, "EUR")
            assert total(client.get("/").text) != first
            choose(client, "PLN")
            assert total(client.get("/").text) == first

    def test_percentages_and_native_prices_are_not_converted(self, tmp_path: Path) -> None:
        with make(tmp_path) as client:
            before = client.get("/positions/usd/AAPL").text
            choose(client, "EUR")
            after = client.get("/positions/usd/AAPL").text
            for text in re.findall("[+\N{MINUS SIGN}-]?\\d+,\\d+%", before):
                assert text in after
            assert re.findall(USD_AMOUNT, before)
            assert re.findall(USD_AMOUNT, after)

    def test_an_unknown_currency_means_pln(self, tmp_path: Path) -> None:
        with make(tmp_path) as client:
            choose(client, "XYZ")
            assert "zł" in total(client.get("/").text)

    def test_the_redirect_goes_back_but_only_to_this_site(self, tmp_path: Path) -> None:
        with make(tmp_path) as client:
            assert (
                client.get("/display?currency=USD&next=/accounts").headers["location"]
                == "/accounts"
            )
            hostile = client.get("/display?currency=USD&next=http://evil.example/")
            assert hostile.headers["location"] == "/"
            assert (
                client.get("/display?currency=USD&next=//evil.example").headers["location"] == "/"
            )


class TestModule:
    def test_parse_and_safe_next(self) -> None:
        assert parse_currency("usd") is Currency.USD
        assert parse_currency("GBP") is Currency.PLN
        assert parse_currency(None) is Currency.PLN
        assert safe_next(None) == "/"
        assert safe_next("/a?b=1") == "/a?b=1"
        assert safe_next("javascript:alert(1)") == "/"
        assert safe_next("https://x") == "/"

    def test_from_pln_converts_only_when_another_currency_is_chosen(self) -> None:
        set_display(Display(Currency.PLN, Decimal(1)))
        assert from_pln(Decimal(100)).currency is Currency.PLN
        set_display(Display(Currency.USD, Decimal("4")))
        converted = from_pln(Decimal(100))
        assert (converted.amount, converted.currency) == (Decimal(25), Currency.USD)
        set_display(Display(Currency.PLN, Decimal(1)))


class TestTaxTab:
    def test_the_tax_estimate_is_in_pln_whatever_currency_is_chosen(self, tmp_path: Path) -> None:
        with make(tmp_path) as client:
            pln = client.get("/accounts?view=tax").text
            choose(client, "USD")
            usd = client.get("/accounts?view=tax").text
        assert "Szacunek podatku od zysków (PIT-38)" in pln
        assert "nie porada podatkowa" in pln
        assert "Rok 2026" in pln
        assert re.findall(TAX_TOTAL, pln, re.S)
        assert re.findall(TAX_TOTAL, usd, re.S)

    def test_without_data_the_tab_explains_what_to_do(self, tmp_path: Path) -> None:
        settings = Settings(data_dir=tmp_path, version="test", demo_mode=False)
        with TestClient(create_app(settings)) as client:
            assert "Brak danych do wyświetlenia" in client.get("/accounts?view=tax").text
