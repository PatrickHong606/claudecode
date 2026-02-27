"""
Worker Registry: maintains worker liveness and capability state in DB.
Marks workers OFFLINE when heartbeat expires.
"""
import asyncio
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from shared.models import Task, Worker
from shared.schemas import HeartbeatPayload

HEARTBEAT_TIMEOUT_SECONDS = 30


class WorkerRegistry:
    def __init__(self, session_factory):
        self._session_factory = session_factory
        self._monitor_task: asyncio.Task | None = None

    def start(self):
        self._monitor_task = asyncio.create_task(self._monitor_loop())

    async def stop(self):
        if self._monitor_task:
            self._monitor_task.cancel()

    async def register(self, payload: HeartbeatPayload):
        async with self._session_factory() as session:
            result = await session.execute(
                select(Worker).where(Worker.worker_id == payload.worker_id)
            )
            worker = result.scalar_one_or_none()
            if worker is None:
                worker = Worker(worker_id=payload.worker_id, registered_at=datetime.utcnow())
                session.add(worker)
            self._apply_heartbeat(worker, payload)
            await session.commit()

    async def heartbeat(self, payload: HeartbeatPayload):
        async with self._session_factory() as session:
            result = await session.execute(
                select(Worker).where(Worker.worker_id == payload.worker_id)
            )
            worker = result.scalar_one_or_none()
            if worker is None:
                # Auto-register on first heartbeat
                worker = Worker(worker_id=payload.worker_id, registered_at=datetime.utcnow())
                session.add(worker)
            self._apply_heartbeat(worker, payload)
            await session.commit()

    async def update_capabilities(self, worker_id: str, capabilities: dict):
        async with self._session_factory() as session:
            result = await session.execute(
                select(Worker).where(Worker.worker_id == worker_id)
            )
            worker = result.scalar_one_or_none()
            if worker:
                worker.capabilities = capabilities
                await session.commit()

    async def find_best_worker(
        self, session: AsyncSession, cleaner_module: str
    ) -> Worker | None:
        """
        Find the worker with the most available capacity that supports the module.
        Returns None if no suitable worker is found.
        """
        result = await session.execute(
            select(Worker).where(Worker.status.in_(["idle", "busy"]))
        )
        workers = result.scalars().all()

        candidates = []
        for w in workers:
            caps = w.capabilities or {}
            mod = caps.get(cleaner_module)
            if not mod:
                continue
            if not mod.get("enabled") or not mod.get("available"):
                continue
            module_max = mod.get("max_concurrent", 1)
            module_current = mod.get("current", 0)
            if module_current >= module_max:
                continue
            if w.current_task_count >= w.max_concurrent:
                continue
            # Score: lower is better (ratio of usage)
            score = w.current_task_count / max(w.max_concurrent, 1)
            candidates.append((score, w))

        if not candidates:
            return None
        candidates.sort(key=lambda x: x[0])
        return candidates[0][1]

    async def _monitor_loop(self):
        while True:
            await asyncio.sleep(15)
            await self._check_dead_workers()

    async def _check_dead_workers(self):
        deadline = datetime.utcnow() - timedelta(seconds=HEARTBEAT_TIMEOUT_SECONDS)
        async with self._session_factory() as session:
            result = await session.execute(
                select(Worker).where(
                    Worker.status.in_(["idle", "busy"]),
                    Worker.last_heartbeat_at < deadline,
                )
            )
            dead_workers = result.scalars().all()
            for worker in dead_workers:
                worker.status = "offline"
                # Reclaim tasks assigned to this worker back to pending
                tasks_result = await session.execute(
                    select(Task).where(
                        Task.assigned_worker_id == worker.worker_id,
                        Task.status.in_(["dispatched", "running"]),
                    )
                )
                for task in tasks_result.scalars().all():
                    task.status = "pending"
                    task.assigned_worker_id = None
            if dead_workers:
                await session.commit()

    @staticmethod
    def _apply_heartbeat(worker: Worker, payload: HeartbeatPayload):
        worker.hostname = payload.hostname
        worker.api_base_url = payload.api_base_url
        worker.status = payload.status
        worker.current_task_count = payload.current_task_count
        worker.max_concurrent = payload.max_concurrent
        worker.capabilities = {
            k: v.model_dump() for k, v in payload.capabilities.items()
        }
        worker.last_heartbeat_at = datetime.utcnow()
