from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from shared.models import ExecutionLog, Task
from shared.schemas import LogEntry, TaskRead
from ..dependencies import get_session

router = APIRouter(prefix="/tasks", tags=["Tasks"])


@router.get("/", response_model=list[TaskRead])
async def list_tasks(
    schedule_id: str | None = None,
    status: str | None = None,
    limit: int = 50,
    session: AsyncSession = Depends(get_session),
):
    q = select(Task).order_by(Task.created_at.desc()).limit(limit)
    if schedule_id:
        q = q.where(Task.schedule_id == schedule_id)
    if status:
        q = q.where(Task.status == status)
    result = await session.execute(q)
    return result.scalars().all()


@router.get("/{task_id}", response_model=TaskRead)
async def get_task(task_id: str, session: AsyncSession = Depends(get_session)):
    result = await session.execute(select(Task).where(Task.id == task_id))
    task = result.scalar_one_or_none()
    if task is None:
        raise HTTPException(404, "Task not found")
    return task


@router.get("/{task_id}/logs", response_model=list[LogEntry])
async def get_task_logs(task_id: str, session: AsyncSession = Depends(get_session)):
    result = await session.execute(
        select(ExecutionLog)
        .where(ExecutionLog.task_id == task_id)
        .order_by(ExecutionLog.timestamp)
    )
    return result.scalars().all()


@router.post("/{task_id}/cancel", status_code=204)
async def cancel_task(task_id: str, session: AsyncSession = Depends(get_session)):
    """
    Mark a pending/dispatched task as cancelled.
    Running tasks cannot be cancelled here (worker controls execution).
    """
    result = await session.execute(select(Task).where(Task.id == task_id))
    task = result.scalar_one_or_none()
    if task is None:
        raise HTTPException(404, "Task not found")
    if task.status not in ("pending", "dispatched"):
        raise HTTPException(409, f"Cannot cancel task in status '{task.status}'")
    task.status = "cancelled"
    await session.commit()
