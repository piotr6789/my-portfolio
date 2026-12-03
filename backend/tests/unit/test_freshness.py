from datetime import UTC, datetime, timedelta

from myportfolio.providers.base import ProviderError
from myportfolio.services.freshness import ErrorKind, Level, RefreshHealth, assess
from myportfolio.services.market_refresh import MarketReport

NOW = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)


def test_recent_prices_are_fresh() -> None:
    result = assess(NOW - timedelta(hours=2), RefreshHealth(), NOW)
    assert result.level is Level.FRESH
    assert not result.needs_attention


def test_old_prices_are_stale() -> None:
    result = assess(NOW - timedelta(hours=40), RefreshHealth(), NOW)
    assert result.level is Level.STALE
    assert result.needs_attention


def test_no_prices_at_all() -> None:
    assert assess(None, RefreshHealth(), NOW).level is Level.NONE


def test_a_failure_newer_than_the_prices_is_a_problem_with_its_reason() -> None:
    health = RefreshHealth()
    health.failed(ErrorKind.QUOTA, NOW - timedelta(minutes=5))
    result = assess(NOW - timedelta(hours=2), health, NOW)
    assert result.level is Level.PROBLEM
    assert result.message is not None
    assert "limit" in result.message


def test_a_later_success_clears_the_problem() -> None:
    health = RefreshHealth()
    health.failed(ErrorKind.NETWORK, NOW - timedelta(hours=1))
    health.ok(NOW - timedelta(minutes=1))
    assert assess(None, health, NOW).level is Level.FRESH


def test_without_health_record_only_the_stored_time_counts() -> None:
    assert assess(NOW, None, NOW).level is Level.FRESH


def report(failed: dict[str, str], priced: tuple[str, ...] = (), fx: str | None = None):  # type: ignore[no-untyped-def]
    return MarketReport(priced=priced, failed=failed, as_of=None, currencies=(), fx_error=fx)


def test_report_error_kinds() -> None:
    assert report({"A": "daily call budget of 20 exhausted"}).error_kind is ErrorKind.QUOTA
    assert report({"A": "EODHD request failed (ConnectError)"}).error_kind is ErrorKind.NETWORK
    assert report({"A": "EODHD returned HTTP 500 for A"}).error_kind is ErrorKind.PROVIDER
    assert report({}, fx="NBP returned HTTP 503").error_kind is ErrorKind.PROVIDER
    assert report({"A": "no API key for eodhd"}).error_kind is None
    assert report({"A": "boom"}, priced=("B",)).error_kind is None
    assert report({}).error_kind is None
    assert issubclass(ProviderError, Exception)
