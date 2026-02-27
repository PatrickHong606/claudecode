from datetime import datetime

from croniter import croniter
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from shared.models import Schedule
from shared.schemas import ScheduleCreate, ScheduleUpdate


class ScheduleService:
    def __init__(self, session: AsyncSession):
        self._s = session

    async def list(self, enabled: bool | None = None) -> list[Schedule]:
        q = select(Schedule)
        if enabled is not None:
            q = q.where(Schedule.enabled == enabled)
        result = await self._s.execute(q.order_by(Schedule.created_at.desc()))
        return result.scalars().all()

    async def get(self, schedule_id: str) -> Schedule | None:
        result = await self._s.execute(
            select(Schedule).where(Schedule.id == schedule_id)
        )
        return result.scalar_one_or_none()

    async def create(self, data: ScheduleCreate) -> Schedule:
        now = datetime.utcnow()
        next_run = self._compute_first_run(data, now)
        schedule = Schedule(
            **data.model_dump(exclude={"cleaner_config"}),
            cleaner_config=data.cleaner_config,
            next_run_at=next_run,
        )
        self._s.add(schedule)
        await self._s.commit()
        await self._s.refresh(schedule)
        return schedule

    async def update(self, schedule_id: str, data: ScheduleUpdate) -> Schedule | None:
        schedule = await self.get(schedule_id)
        if schedule is None:
            return None
        for field, value in data.model_dump(exclude_none=True).items():
            setattr(schedule, field, value)
        schedule.updated_at = datetime.utcnow()
        await self._s.commit()
        await self._s.refresh(schedule)
        return schedule

    async def delete(self, schedule_id: str) -> bool:
        schedule = await self.get(schedule_id)
        if schedule is None:
            return False
        await self._s.delete(schedule)
        await self._s.commit()
        return True

    @staticmethod
    def _compute_first_run(data: ScheduleCreate, now: datetime) -> datetime | None:
        if data.schedule_type == "once":
            return now
        if data.schedule_type == "interval":
            from datetime import timedelta
            return now + timedelta(seconds=data.interval_seconds)
        if data.schedule_type == "cron":
            return croniter(data.cron_expr, now).get_next(datetime)
        return None
