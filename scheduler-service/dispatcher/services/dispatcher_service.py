"""
Dispatcher: polls pending tasks and pushes them to suitable workers via HTTP.
"""
import asyncio
import logging
from datetime import datetime

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from shared.models import Task
from shared.schemas import TaskAssignment
from .worker_registry import WorkerRegistry

log = logging.getLogger(__name__)

DISPATCH_INTERVAL_SECONDS = 5
MAX_DISPATCH_BATCH = 20


class DispatcherService:
    def __init__(self, session_factory, registry: WorkerRegistry):
        self._session_factory = session_factory
        self._registry = registry
        self._dispatch_task: asyncio.Task | None = None
        self._http = httpx.AsyncClient(timeout=10.0)

    async def start(self):
        self._registry.start()
        self._dispatch_task = asyncio.create_task(self._dispatch_loop())
        log.info("Dispatcher started")

    async def stop(self):
        await self._registry.stop()
        if self._dispatch_task:
            self._dispatch_task.cancel()
        await self._http.aclose()

    async def _dispatch_loop(self):
        while True:
            try:
                await self._dispatch_batch()
            except Exception:
                log.exception("Error in dispatch loop")
            await asyncio.sleep(DISPATCH_INTERVAL_SECONDS)

    async def _dispatch_batch(self):
        async with self._session_factory() as session:
            tasks = await self._get_pending_tasks(session)
            for task in tasks:
                await self._try_dispatch(session, task)
            await session.commit()

    async def _get_pending_tasks(self, session: AsyncSession) -> list[Task]:
        result = await session.execute(
            select(Task)
            .where(Task.status == "pending")
            .order_by(Task.priority.desc(), Task.created_at.asc())
            .limit(MAX_DISPATCH_BATCH)
            .with_for_update(skip_locked=True)
        )
        return result.scalars().all()

    async def _try_dispatch(self, session: AsyncSession, task: Task):
        # Load schedule for payload info
        from shared.models import Schedule
        sched_result = await session.execute(
            select(Schedule).where(Schedule.id == task.schedule_id)
        )
        schedule = sched_result.scalar_one_or_none()
        if schedule is None:
            task.status = "failed"
            task.error_message = "Schedule not found"
            return

        worker = await self._registry.find_best_worker(session, schedule.cleaner_module)
        if worker is None:
            log.debug("No available worker for module %s", schedule.cleaner_module)
            return

        assignment = TaskAssignment(
            task_id=str(task.id),
            schedule_id=str(task.schedule_id),
            cleaner_module=schedule.cleaner_module,
            payload={
                "doc_source": schedule.doc_source,
                **(schedule.cleaner_config or {}),
            },
            priority=task.priority,
        )

        accepted = await self._call_worker_assign(worker.api_base_url, assignment)
        if accepted:
            task.status = "dispatched"
            task.assigned_worker_id = worker.worker_id
            task.dispatched_at = datetime.utcnow()
            task.attempt_count += 1
            log.info("Task %s dispatched to worker %s", task.id, worker.worker_id)
        else:
            log.warning(
                "Worker %s rejected task %s", worker.worker_id, task.id
            )

    async def _call_worker_assign(self, api_base_url: str, assignment: TaskAssignment) -> bool:
        try:
            resp = await self._http.post(
                f"{api_base_url}/tasks/assign",
                json=assignment.model_dump(),
            )
            if resp.status_code == 200:
                return resp.json().get("accepted", False)
            return False
        except Exception as exc:
            log.warning("Failed to reach worker at %s: %s", api_base_url, exc)
            return False
