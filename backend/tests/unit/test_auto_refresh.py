import asyncio
import json
import tempfile
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import Engine, create_engine

from myportfolio.db.models import Base
from myportfolio.domain.income import ike_contributions
from myportfolio.domain.ledger import Deposit
from myportfolio.domain.limits import IKE_YEARLY_LIMIT_PLN
from myportfolio.domain.money import Currency, Money
from myportfolio.providers.base import DailyBudget, QuotaExceededError
from myportfolio.providers.symbols import PROVIDER_EODHD, PROVIDER_TWELVE_DATA
from myportfolio.services import auto_refresh
from myportfolio.services.auto_refresh import Plan, State, in_session, plan

US, EU = PROVIDER_TWELVE_DATA, PROVIDER_EODHD
BOTH = frozenset({US, EU})


ENGINES: list[Engine] = []


def new_engine() -> Engine:
    """A file database: the loop reads it from worker threads, where memory would be empty."""
    engine = create_engine(f"sqlite:///{tempfile.mkdtemp()}/state.db")
    Base.metadata.create_all(engine)
    ENGINES.append(engine)
    return engine


@pytest.fixture(autouse=True)
def dispose_engines() -> Iterator[None]:
    yield
    while ENGINES:
        ENGINES.pop().dispose()


def at(day: str, hh: int, mm: int = 0) -> datetime:
    """A Warsaw wall-clock time in winter (UTC+1)."""
    return datetime.fromisoformat(f"{day}T{hh:02d}:{mm:02d}:00+01:00").astimezone(UTC)


THURSDAY, SATURDAY = "2026-12-03", "2026-12-05"


class TestSessions:
    def test_us_and_europe_have_their_own_hours(self) -> None:
        assert in_session(US, at(THURSDAY, 16, 0))
        assert not in_session(US, at(THURSDAY, 12, 0))
        assert in_session(EU, at(THURSDAY, 12, 0))
        assert not in_session(EU, at(THURSDAY, 20, 0))

    def test_weekends_are_closed(self) -> None:
        assert not in_session(US, at(SATURDAY, 17, 0))
        assert not in_session(EU, at(SATURDAY, 11, 0))


class TestPlan:
    def test_the_first_run_of_a_day_is_a_full_refresh_whatever_the_hour(self) -> None:
        assert plan(State(), at(THURSDAY, 3), BOTH, 60) == Plan(True, frozenset())
        old = State(full_day=date(2026, 12, 2))
        assert plan(old, at(THURSDAY, 23), BOTH, 60).full

    def test_after_the_full_refresh_only_open_sessions_get_quotes(self) -> None:
        state = State(full_day=date(2026, 12, 3))
        assert plan(state, at(THURSDAY, 12), BOTH, 60) == Plan(False, frozenset({EU}))
        assert plan(state, at(THURSDAY, 17), BOTH, 60) == Plan(False, frozenset({US, EU}))
        assert plan(state, at(THURSDAY, 21), BOTH, 60) == Plan(False, frozenset({US}))
        assert plan(state, at(THURSDAY, 23), BOTH, 60).nothing

    def test_quotes_respect_the_interval_and_europe_waits_twice_as_long(self) -> None:
        now = at(THURSDAY, 17)
        state = State(
            full_day=date(2026, 12, 3),
            quotes_at={US: now - timedelta(minutes=59), EU: now - timedelta(minutes=119)},
        )
        assert plan(state, now, BOTH, 60).nothing
        later = now + timedelta(minutes=1)
        assert plan(state, later, BOTH, 60) == Plan(False, frozenset({US, EU}))

    def test_providers_without_a_key_are_never_asked(self) -> None:
        state = State(full_day=date(2026, 12, 3))
        assert plan(state, at(THURSDAY, 17), frozenset({US}), 60) == Plan(False, frozenset({US}))
        assert plan(state, at(THURSDAY, 17), frozenset({"manual"}), 60).nothing

    def test_a_day_is_judged_in_warsaw_time(self) -> None:
        late = datetime(2026, 12, 3, 23, 30, tzinfo=UTC)  # 00:30 on the 4th in Warsaw
        assert plan(State(full_day=date(2026, 12, 3)), late, BOTH, 60).full


class TestState:
    def test_it_round_trips_through_the_database(self) -> None:
        engine = new_engine()
        assert auto_refresh.load_state(engine) == State()
        saved = State(date(2026, 12, 3), {US: at(THURSDAY, 17)})
        auto_refresh.save_state(engine, saved)
        assert auto_refresh.load_state(engine) == saved


class Recorder:
    def __init__(self, full_result: bool = True, fail: bool = False) -> None:
        self.calls: list[str] = []
        self.full_result, self.fail = full_result, fail

    def full(self) -> bool:
        self.calls.append("full")
        if self.fail:
            raise RuntimeError("boom")
        return self.full_result

    def quotes(self, which: frozenset[str]) -> None:
        self.calls.append("quotes:" + ",".join(sorted(which)))


def run_loop(
    recorder: Recorder, ticks: int, now: datetime, providers: frozenset[str] = BOTH
) -> tuple[Engine, list[str]]:
    engine = new_engine()
    events: list[str] = []

    async def no_sleep(_: float) -> None:
        return None

    asyncio.run(
        auto_refresh.run(
            engine,
            lambda: providers,
            recorder.full,
            recorder.quotes,
            60,
            log=lambda event, **_: events.append(event),
            clock=lambda: now,
            sleep=no_sleep,
            ticks=ticks,
        )
    )
    return engine, events


class TestLoop:
    def test_full_refresh_first_then_quotes_only_when_due(self) -> None:
        recorder = Recorder()
        engine, events = run_loop(recorder, 3, at(THURSDAY, 17))
        # the full refresh counts as the quotes of the moment, so nothing else is due yet
        assert recorder.calls == ["full"]
        assert events == ["auto_refresh_full"]
        assert auto_refresh.load_state(engine).full_day == date(2026, 12, 3)

    def test_a_failed_full_refresh_does_not_stop_the_loop_nor_mark_the_day_done(self) -> None:
        recorder = Recorder(fail=True)
        engine, events = run_loop(recorder, 3, at(THURSDAY, 17))
        assert recorder.calls == ["full"] * 3
        assert events == ["auto_refresh_failed"] * 3
        assert auto_refresh.load_state(engine).full_day is None

    def test_an_offline_refresh_without_prices_is_retried(self) -> None:
        recorder = Recorder(full_result=False)
        engine, _ = run_loop(recorder, 2, at(THURSDAY, 17))
        assert recorder.calls == ["full", "full"]
        assert auto_refresh.load_state(engine).full_day is None

    def test_without_any_provider_nothing_runs(self) -> None:
        recorder = Recorder()
        run_loop(recorder, 2, at(THURSDAY, 17), providers=frozenset())
        assert recorder.calls == []

    def test_quotes_run_once_the_interval_has_passed(self) -> None:
        engine = new_engine()
        auto_refresh.save_state(engine, State(date(2026, 12, 3), {US: at(THURSDAY, 15, 40)}))
        recorder = Recorder()
        events: list[str] = []

        async def no_sleep(_: float) -> None:
            return None

        asyncio.run(
            auto_refresh.run(
                engine, lambda: frozenset({US}), recorder.full, recorder.quotes, 60,
                log=lambda event, **_: events.append(event),
                clock=lambda: at(THURSDAY, 17), sleep=no_sleep, ticks=2,
            )
        )  # fmt: skip
        assert recorder.calls == [f"quotes:{US}"]  # the second tick is inside the interval
        assert events == ["auto_refresh_quotes"]


class TestHistory:
    def test_calls_are_kept_for_todays_prices_until_europe_closes(self) -> None:
        assert auto_refresh.history_reserve(at(THURSDAY, 8)) == 12
        assert auto_refresh.history_reserve(at(THURSDAY, 12)) == 12
        assert auto_refresh.history_reserve(at(THURSDAY, 18)) == 2
        assert auto_refresh.history_reserve(at(SATURDAY, 12)) == 2

    def test_the_loop_backfills_after_every_refresh_check(self) -> None:
        engine = new_engine()
        asked: list[datetime] = []

        async def no_sleep(_: float) -> None:
            return None

        recorder = Recorder()
        asyncio.run(
            auto_refresh.run(
                engine, lambda: BOTH, recorder.full, recorder.quotes, 60,
                clock=lambda: at(THURSDAY, 17), sleep=no_sleep, ticks=2, backfill=asked.append,
            )
        )  # fmt: skip
        assert asked == [at(THURSDAY, 17)] * 2


class TestDailyBudget:
    def test_it_counts_across_instances_like_a_restart(self, tmp_path: Path) -> None:
        path = tmp_path / "cache" / "budget.json"
        day = date(2026, 12, 3)
        DailyBudget(path, 2, today=lambda: day).spend()
        again = DailyBudget(path, 2, today=lambda: day)
        assert again.remaining == 1
        again.spend()
        with pytest.raises(QuotaExceededError):
            again.spend()
        assert json.loads(path.read_text(encoding="utf-8")) == {"day": "2026-12-03", "used": 2}

    def test_a_new_day_starts_again_and_a_damaged_file_counts_as_unused(
        self, tmp_path: Path
    ) -> None:
        path = tmp_path / "budget.json"
        DailyBudget(path, 1, today=lambda: date(2026, 12, 3)).spend()
        assert DailyBudget(path, 1, today=lambda: date(2026, 12, 4)).remaining == 1
        path.write_text("{not json")
        assert DailyBudget(path, 1, today=lambda: date(2026, 12, 4)).remaining == 1


class TestIkeLimit:
    def test_paying_in_exactly_the_limit_leaves_nothing_and_is_not_over(self) -> None:
        limit = IKE_YEARLY_LIMIT_PLN[2026]
        deposit = Deposit("ike", date(2026, 4, 9), "k", Money(limit, Currency.PLN))
        year = ike_contributions([deposit], "ike", IKE_YEARLY_LIMIT_PLN, date(2026, 12, 3))[2026]
        assert year.remaining == Decimal(0)
        assert not year.exceeded

    def test_the_2026_limit_matches_the_brokers_figure(self) -> None:
        assert IKE_YEARLY_LIMIT_PLN[2026] == Decimal("28260")
