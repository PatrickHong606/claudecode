from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from shared.schemas import ScheduleCreate, ScheduleRead, ScheduleUpdate
from ..dependencies import get_session
from ..services.schedule_service import ScheduleService

router = APIRouter(prefix="/schedules", tags=["Schedules"])


def _svc(session: AsyncSession = Depends(get_session)) -> ScheduleService:
    return ScheduleService(session)


@router.get("/", response_model=list[ScheduleRead])
async def list_schedules(enabled: bool | None = None, svc: ScheduleService = Depends(_svc)):
    return await svc.list(enabled=enabled)


@router.get("/{schedule_id}", response_model=ScheduleRead)
async def get_schedule(schedule_id: str, svc: ScheduleService = Depends(_svc)):
    obj = await svc.get(schedule_id)
    if obj is None:
        raise HTTPException(404, "Schedule not found")
    return obj


@router.post("/", response_model=ScheduleRead, status_code=201)
async def create_schedule(data: ScheduleCreate, svc: ScheduleService = Depends(_svc)):
    return await svc.create(data)


@router.patch("/{schedule_id}", response_model=ScheduleRead)
async def update_schedule(
    schedule_id: str, data: ScheduleUpdate, svc: ScheduleService = Depends(_svc)
):
    obj = await svc.update(schedule_id, data)
    if obj is None:
        raise HTTPException(404, "Schedule not found")
    return obj


@router.delete("/{schedule_id}", status_code=204)
async def delete_schedule(schedule_id: str, svc: ScheduleService = Depends(_svc)):
    if not await svc.delete(schedule_id):
        raise HTTPException(404, "Schedule not found")
