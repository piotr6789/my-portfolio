"""Keep real prices fresh without clicking, inside the free plans' limits.

* Once a day (the first time the app is up that day): closes, NBP rates and quotes.
* During each provider's market session: only the latest quotes, every ``refresh_minutes`` for
  Twelve Data (800 calls a day on the free plan, so hourly is cheap) and twice as rarely for EODHD
  (20 calls a day: a full refresh takes about 4, the rest are quotes, and a persistent counter stops
  everything before the limit).

The schedule is a pure function of the stored state and the clock, so it is easy to test; the loop
around it only sleeps, runs the due work in a thread and records what it did."""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import Engine

from myportfolio.db.models import MetaRow
from myportfolio.db.session import session_scope
from myportfolio.providers.symbols import PROVIDER_EODHD, PROVIDER_TWELVE_DATA

WARSAW = ZoneInfo("Europe/Warsaw")
# Sessions in Warsaw time: US 15:30-22:00 (a little after the close, for the last price),
# Europe 9:00-17:30.
SESSIONS = {
    PROVIDER_TWELVE_DATA: (time(15, 30), time(22, 5)),
    PROVIDER_EODHD: (time(9, 0), time(17, 35)),
}
INTERVAL_FACTOR = {PROVIDER_TWELVE_DATA: 1, PROVIDER_EODHD: 2}
TICK_SECONDS = 300
FIRST_DELAY_SECONDS = 20
FULL_DAY_KEY = "auto_full_day"
QUOTES_KEY = "auto_quotes_at:"
# calls of a daily budget that fetching old history leaves for today's prices
RESERVE_UNTIL_EUROPE_CLOSES = 12
RESERVE_AFTER_EUROPE_CLOSES = 2


@dataclass
class State:
    full_day: date | None = None
    quotes_at: dict[str, datetime] = field(default_factory=dict)


@dataclass(frozen=True)
class Plan:
    full: bool
    quotes: frozenset[str]

    @property
    def nothing(self) -> bool:
        return not self.full and not self.quotes


def in_session(provider: str, now: datetime) -> bool:
    local = now.astimezone(WARSAW)
    start, end = SESSIONS[provider]
    return local.weekday() < 5 and start <= local.time() <= end


def history_reserve(now: datetime) -> int:
    local = now.astimezone(WARSAW)
    closed = local.weekday() >= 5 or local.time() > SESSIONS[PROVIDER_EODHD][1]
    return RESERVE_AFTER_EUROPE_CLOSES if closed else RESERVE_UNTIL_EUROPE_CLOSES


def plan(state: State, now: datetime, providers: frozenset[str], refresh_minutes: int) -> Plan:
    """What is due now. Quotes are only for providers whose session is open."""
    today = now.astimezone(WARSAW).date()
    if state.full_day != today:
        return Plan(True, frozenset())
    due = set()
    for provider in providers:
        if provider not in SESSIONS or not in_session(provider, now):
            continue
        every = timedelta(minutes=refresh_minutes * INTERVAL_FACTOR[provider])
        last = state.quotes_at.get(provider)
        if last is None or now - last >= every:
            due.add(provider)
    return Plan(False, frozenset(due))


def load_state(engine: Engine) -> State:
    state = State()
    with session_scope(engine) as session:
        for row in session.query(MetaRow).filter(MetaRow.key.like("auto_%")):
            if row.key == FULL_DAY_KEY:
                state.full_day = date.fromisoformat(row.value)
            elif row.key.startswith(QUOTES_KEY):
                state.quotes_at[row.key.removeprefix(QUOTES_KEY)] = datetime.fromisoformat(
                    row.value
                )
    return state


def save_state(engine: Engine, state: State) -> None:
    with session_scope(engine) as session:
        if state.full_day is not None:
            session.merge(MetaRow(key=FULL_DAY_KEY, value=state.full_day.isoformat()))
        for provider, at in state.quotes_at.items():
            session.merge(MetaRow(key=QUOTES_KEY + provider, value=at.isoformat()))


async def run(
    engine: Engine,
    providers: Callable[[], frozenset[str]],
    full_refresh: Callable[[], bool],
    quote_refresh: Callable[[frozenset[str]], None],
    refresh_minutes: int,
    log: Callable[..., None] = lambda *a, **k: None,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    sleep: Callable[[float], "asyncio.Future[None]"] = asyncio.sleep,  # type: ignore[assignment]
    ticks: int | None = None,
    backfill: Callable[[datetime], None] | None = None,
) -> None:
    """The loop. ``full_refresh`` returns whether it got prices (a day without a connection is not
    marked done, so it is tried again); a failing job never stops the loop."""
    await sleep(FIRST_DELAY_SECONDS)
    count = 0
    while ticks is None or count < ticks:
        count += 1
        available = providers()
        if available:
            now = clock()
            state = await asyncio.to_thread(load_state, engine)
            due = plan(state, now, available, refresh_minutes)
            try:
                if due.full:
                    if await asyncio.to_thread(full_refresh):
                        state.full_day = now.astimezone(WARSAW).date()
                        for provider in available:
                            state.quotes_at[provider] = now
                        log("auto_refresh_full")
                elif due.quotes:
                    await asyncio.to_thread(quote_refresh, due.quotes)
                    for provider in due.quotes:
                        state.quotes_at[provider] = now
                    log("auto_refresh_quotes", providers=sorted(due.quotes))
                await asyncio.to_thread(save_state, engine, state)
                if backfill is not None:
                    await asyncio.to_thread(backfill, now)
            except Exception as error:
                log("auto_refresh_failed", error=type(error).__name__)
        await sleep(TICK_SECONDS)
