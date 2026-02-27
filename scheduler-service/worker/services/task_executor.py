"""
TaskExecutor: core execution engine.

Responsibilities:
  - Semaphore-based concurrency control (per worker max_concurrent_tasks)
  - Per-module concurrency control (max_concurrent per module)
  - asyncio.timeout for deadline enforcement
  - Cancel + cleanup on timeout
  - Direct DB writes for task status and execution logs
"""
import asyncio
import logging
import uuid
from datetime import datetime

from sqlalchemy import select

from shared.models import ExecutionLog, Task
from shared.schemas import TaskAssignment
from ..adapters.registry import AdapterRegistry

log = logging.getLogger(__name__)


class TaskExecutor:
    def __init__(self, config: dict, adapter_registry: AdapterRegistry, session_factory):
        self._config = config
        self._registry = adapter_registry
        self._session_factory = session_factory

        capacity = config.get("capacity", {})
        self._global_semaphore = asyncio.Semaphore(
            capacity.get("max_concurrent_tasks", 3)
        )
        # Per-module semaphores built from config
        self._module_semaphores: dict[str, asyncio.Semaphore] = {}
        for module_name, mcfg in config.get("modules", {}).items():
            if mcfg.get("enabled", False):
                self._module_semaphores[module_name] = asyncio.Semaphore(
                    mcfg.get("max_concurrent", 1)
                )

        # Track running asyncio tasks
        self._running: dict[str, asyncio.Task] = {}

    @property
    def current_task_count(self) -> int:
        return len(self._running)

    def module_current_count(self, module_name: str) -> int:
        sem = self._module_semaphores.get(module_name)
        if sem is None:
            return 0
        capacity = self._config["modules"][module_name].get("max_concurrent", 1)
        return capacity - sem._value  # running = max - available

    def submit(self, assignment: TaskAssignment) -> bool:
        """
        Non-blocking: launch asyncio task and return immediately.
        Returns False if module is at capacity.
        """
        mod_sem = self._module_semaphores.get(assignment.cleaner_module)
        if mod_sem is not None and mod_sem._value == 0:
            return False  # Module at capacity

        t = asyncio.create_task(self._execute(assignment))
        self._running[assignment.task_id] = t
        t.add_done_callback(lambda _: self._running.pop(assignment.task_id, None))
        return True

    async def _execute(self, assignment: TaskAssignment):
        module_name = assignment.cleaner_module
        module_cfg = self._config.get("modules", {}).get(module_name, {})
        timeout_secs = module_cfg.get("timeout_seconds", 300)

        adapter = self._registry.get(module_name)
        mod_sem = self._module_semaphores.get(module_name)
        remote_job_id: str | None = None

        async with self._global_semaphore:
            async with (mod_sem if mod_sem else _null_context()):
                try:
                    await self._update_task(assignment.task_id, "running", started_at=datetime.utcnow())
                    await self._log(assignment.task_id, "info", "Task started")

                    remote_job_id = await adapter.submit(assignment.task_id, assignment.payload)
                    await self._log(assignment.task_id, "info", f"Submitted to local service → job_id={remote_job_id}")

                    async with asyncio.timeout(timeout_secs):
                        result = await adapter.wait_result(remote_job_id)

                    await self._update_task(
                        assignment.task_id,
                        "completed",
                        result_summary=result,
                        completed_at=datetime.utcnow(),
                    )
                    await self._log(assignment.task_id, "info", "Task completed successfully")
                    log.info("Task %s completed", assignment.task_id)

                except asyncio.TimeoutError:
                    await self._log(
                        assignment.task_id, "error",
                        f"Task timed out after {timeout_secs}s — sending cancel to local service"
                    )
                    if remote_job_id:
                        await adapter.cancel(remote_job_id)
                    await self._update_task(
                        assignment.task_id, "timeout",
                        error_message=f"Timed out after {timeout_secs}s",
                        completed_at=datetime.utcnow(),
                    )
                    log.warning("Task %s timed out", assignment.task_id)

                except Exception as exc:
                    await self._log(assignment.task_id, "error", str(exc))
                    await self._maybe_retry_or_fail(assignment.task_id, str(exc))
                    log.exception("Task %s failed", assignment.task_id)

    async def _maybe_retry_or_fail(self, task_id: str, error: str):
        async with self._session_factory() as session:
            result = await session.execute(select(Task).where(Task.id == task_id))
            task = result.scalar_one_or_none()
            if task and task.attempt_count < task.max_retries:
                task.status = "pending"
                task.assigned_worker_id = None
                task.error_message = f"Attempt {task.attempt_count} failed: {error}"
                await self._log(task_id, "warning",
                                f"Will retry (attempt {task.attempt_count}/{task.max_retries})")
            else:
                task.status = "failed"
                task.error_message = error
                task.completed_at = datetime.utcnow()
            await session.commit()

    async def _update_task(self, task_id: str, status: str, **kwargs):
        async with self._session_factory() as session:
            result = await session.execute(select(Task).where(Task.id == task_id))
            task = result.scalar_one_or_none()
            if task:
                task.status = status
                for k, v in kwargs.items():
                    setattr(task, k, v)
                await session.commit()

    async def _log(self, task_id: str, level: str, message: str):
        async with self._session_factory() as session:
            entry = ExecutionLog(
                id=str(uuid.uuid4()),
                task_id=task_id,
                worker_id=self._config.get("worker_id", "unknown"),
                level=level,
                message=message,
                timestamp=datetime.utcnow(),
            )
            session.add(entry)
            await session.commit()


class _null_context:
    """Async context manager no-op, used when no module semaphore exists."""
    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        pass
