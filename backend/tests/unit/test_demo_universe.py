from collections import Counter

from myportfolio.demo.universe import (
    CRYPTO_ETFS,
    CRYPTO_STOCKS,
    EUROPE_STOCKS,
    GPW_FUTURES,
    GPW_STOCKS,
    MAJOR,
    MINOR,
    PROVIDER_EODHD,
    PROVIDER_SYNTHETIC,
    PROVIDER_TWELVE_DATA,
    UCITS_ETFS,
    UNIVERSE,
    US_ETFS,
    US_STOCKS,
)


def test_the_universe_covers_every_market_the_roadmap_asks_for() -> None:
    assert len(US_ETFS) + len(UCITS_ETFS) == 8
    assert len(US_STOCKS) == 8
    assert len(GPW_STOCKS) == 8
    assert len(EUROPE_STOCKS) >= 5
    assert len(GPW_FUTURES) == 8
    assert len(CRYPTO_STOCKS) + len(CRYPTO_ETFS) == 8
    assert len(UNIVERSE) == 8 + 8 + 8 + len(EUROPE_STOCKS) + 8 + 8


def test_symbols_are_unique() -> None:
    symbols = [spec.symbol for spec in UNIVERSE]
    assert len(symbols) == len(set(symbols))


def test_london_stocks_are_quoted_in_pence_and_everything_else_in_major_units() -> None:
    for spec in UNIVERSE:
        if spec.provider_symbol.endswith(".LSE"):
            assert spec.price_unit == MINOR
            assert spec.currency == "GBP"
        else:
            assert spec.price_unit == MAJOR


def test_provider_split_matches_what_the_free_plans_cover() -> None:
    counts = Counter(spec.provider for spec in UNIVERSE)
    assert counts[PROVIDER_TWELVE_DATA] == 6 + 8 + 8  # US ETFs, US stocks and crypto listings
    assert counts[PROVIDER_SYNTHETIC] == 8
    assert counts[PROVIDER_EODHD] == 2 + 8 + len(EUROPE_STOCKS)
    for spec in UNIVERSE:
        if spec.provider == PROVIDER_TWELVE_DATA:
            assert spec.country == "US"
            assert "." not in spec.provider_symbol  # bare US ticker


def test_eodhd_symbols_carry_an_exchange_suffix_and_warsaw_is_in_pln() -> None:
    for spec in UNIVERSE:
        if spec.provider == PROVIDER_EODHD:
            assert spec.provider_symbol.startswith(f"{spec.symbol}.")
    assert {s.currency for s in GPW_STOCKS} == {"PLN"}


def test_every_future_points_at_a_gpw_stock_and_follows_the_series_naming() -> None:
    underlyings = {s.symbol for s in GPW_STOCKS}
    for future in GPW_FUTURES:
        assert future.underlying in underlyings
        assert future.symbol == f"F{future.underlying}Z26"
        assert future.kind == "future"
        assert future.currency == "PLN"
