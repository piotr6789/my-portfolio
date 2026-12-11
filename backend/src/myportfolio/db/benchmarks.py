"""Stored index levels (public market data, not part of the owner's portfolio)."""

from collections.abc import Mapping
from datetime import date
from decimal import Decimal

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from myportfolio.db.models import BenchmarkPointRow
from myportfolio.db.session import session_scope
from myportfolio.domain.money import Currency
from myportfolio.domain.performance import Benchmark

# key -> (name, the currency the index is counted in)
KNOWN = {"sp500": ("S&P 500", Currency.USD), "wig": ("WIG", Currency.PLN)}


def store_benchmark(session: Session, key: str, closes: Mapping[date, Decimal]) -> None:
    for day, close in closes.items():
        session.merge(BenchmarkPointRow(key=key, day=day, close=close))


def load_benchmarks(engine: Engine) -> dict[str, Benchmark]:
    closes: dict[str, dict[date, Decimal]] = {}
    with session_scope(engine) as session:
        for row in session.scalars(select(BenchmarkPointRow)):
            closes.setdefault(row.key, {})[row.day] = row.close
    return {
        key: Benchmark(key, name, currency, closes[key])
        for key, (name, currency) in KNOWN.items()
        if key in closes
    }
