"""Daily verified backup of the real data, run by the app itself (real mode only)."""

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime

import structlog
from fastapi import FastAPI

from myportfolio.db.bootstrap import database_filename
from myportfolio.db.repository import load_entries
from myportfolio.db.session import session_scope
from myportfolio.services import backup

FIRST_DELAY_SECONDS = 60
TICK_SECONDS = 3600


@dataclass
class BackupStatus:
    last_ok: datetime | None = None
    failing: bool = False


def start(app: FastAPI) -> "asyncio.Task[None] | None":
    settings = app.state.settings
    if settings.demo_mode or not settings.backups or not hasattr(app.state, "db"):
        return None
    log = structlog.get_logger("myportfolio.backup")
    status: BackupStatus = app.state.backup_status
    database = settings.data_dir / database_filename(settings)

    def due_and_useful() -> bool:
        latest = backup.list_backups(settings.data_dir)
        if latest and latest[0].created_at.date() == datetime.now(UTC).date():
            status.last_ok = status.last_ok or latest[0].created_at
            return False
        with session_scope(app.state.db) as session:
            return bool(load_entries(session))  # nothing imported yet: nothing to protect

    def run_once() -> None:
        if not due_and_useful():
            return
        try:
            info = backup.backup_and_verify(settings.data_dir, database, settings.backups_keep)
        except (backup.BackupError, OSError) as error:
            status.failing = True
            log.error("backup_failed", error=type(error).__name__)
        else:
            status.last_ok, status.failing = info.created_at, False
            log.info("backup_done")

    async def loop() -> None:
        await asyncio.sleep(FIRST_DELAY_SECONDS)
        while True:
            try:
                await asyncio.to_thread(run_once)
            except Exception as error:  # a failing job must never stop the loop
                status.failing = True
                log.error("backup_failed", error=type(error).__name__)
            await asyncio.sleep(TICK_SECONDS)

    return asyncio.create_task(loop())
