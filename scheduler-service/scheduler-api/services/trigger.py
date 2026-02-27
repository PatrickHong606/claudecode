"""
APScheduler-based trigger: scans schedules and creates Task rows.
Runs inside the scheduler-api process.
"""
import uuid
from datetime import datetime, timedelta

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from croniter import croniter
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from shared.models import Schedule, Task


class TriggerService:
    def __init__(self, session_factory):
        self._session_factory = session_factory
        self._scheduler = AsyncIOScheduler()

    def start(self):
        # Scan every minute for due schedules
        self._scheduler.add_job(
            self._scan,
            trigger="interval",
            seconds=60,
            id="scan_schedules",
            replace_existing=True,
        )
        self._scheduler.start()

    def stop(self):
        self._scheduler.shutdown(wait=False)

    async def _scan(self):
        now = datetime.utcnow()
        async with self._session_factory() as session:
            result = await session.execute(
                select(Schedule).where(
                    Schedule.enabled == True,
                    Schedule.next_run_at <= now,
                )
            )
            schedules = result.scalars().all()
            for schedule in schedules:
                await self._fire(session, schedule, now)
            await session.commit()

    async def _fire(self, session: AsyncSession, schedule: Schedule, now: datetime):
        task = Task(
            id=str(uuid.uuid4()),
            schedule_id=schedule.id,
            status="pending",
            priority=schedule.priority,
            attempt_count=0,
            max_retries=schedule.max_retries,
        )
        session.add(task)
        schedule.last_run_at = now
        schedule.next_run_at = self._compute_next(schedule, now)

    @staticmethod
    def _compute_next(schedule: Schedule, now: datetime) -> datetime | None:
        if schedule.schedule_type == "once":
            # Disable after firing once
            schedule.enabled = False
            return None
        if schedule.schedule_type == "interval":
            return now + timedelta(seconds=schedule.interval_seconds)
        if schedule.schedule_type == "cron":
            return croniter(schedule.cron_expr, now).get_next(datetime)
        return None
