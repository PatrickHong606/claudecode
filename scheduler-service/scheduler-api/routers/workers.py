from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from shared.models import Worker
from shared.schemas import WorkerRead
from ..dependencies import get_session

router = APIRouter(prefix="/workers", tags=["Workers"])


@router.get("/", response_model=list[WorkerRead])
async def list_workers(
    status: str | None = None,
    session: AsyncSession = Depends(get_session),
):
    q = select(Worker).order_by(Worker.registered_at.desc())
    if status:
        q = q.where(Worker.status == status)
    result = await session.execute(q)
    return result.scalars().all()
