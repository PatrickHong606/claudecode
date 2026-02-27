"""
SyncServiceAdapter: for local services that block until the job is done
(single synchronous POST with result in response body).

The blocking call is run in a thread pool via asyncio.to_thread so the
event loop is never blocked. Cancel is best-effort (cannot truly interrupt
a running thread, but signals the service and cancels the awaitable future).

Expected sync service interface (minimal):
  POST {submit_path}  → blocks → {"status": "completed", "result": {...}}
  GET  {health_path}  → {"status": "ok"}
  DELETE {cancel_path}/{job_id}  → 204  (best-effort, may arrive late)
"""
import asyncio
import logging

import httpx

from .base import BaseServiceAdapter

log = logging.getLogger(__name__)


class SyncServiceAdapter(BaseServiceAdapter):
    def __init__(self, endpoint: str, paths: dict, timeout_seconds: int = 300):
        self._endpoint = endpoint.rstrip("/")
        self._paths = paths
        self._timeout_seconds = timeout_seconds
        # Tracks in-flight futures keyed by job_id
        self._futures: dict[str, asyncio.Future] = {}

    async def submit(self, job_id: str, payload: dict) -> str:
        """
        Kick off the blocking call in a thread. Returns immediately.
        wait_result() will await the future.
        """
        loop = asyncio.get_running_loop()
        future: asyncio.Future = loop.create_future()
        self._futures[job_id] = future

        asyncio.create_task(self._run_in_thread(job_id, payload, future))
        return job_id  # local job_id == remote for sync services

    async def _run_in_thread(self, job_id: str, payload: dict, future: asyncio.Future):
        try:
            result = await asyncio.to_thread(self._blocking_call, job_id, payload)
            if not future.done():
                future.set_result(result)
        except Exception as exc:
            if not future.done():
                future.set_exception(exc)

    def _blocking_call(self, job_id: str, payload: dict) -> dict:
        resp = httpx.post(
            f"{self._endpoint}{self._paths['submit']}",
            json={"job_id": job_id, "payload": payload},
            timeout=self._timeout_seconds,
        )
        resp.raise_for_status()
        data = resp.json()
        if data.get("status") == "failed":
            raise RuntimeError(data.get("error", "Local service failed"))
        return data.get("result", {})

    async def wait_result(self, remote_job_id: str) -> dict:
        future = self._futures.get(remote_job_id)
        if future is None:
            raise RuntimeError(f"No future for job {remote_job_id}")
        try:
            return await future
        finally:
            self._futures.pop(remote_job_id, None)

    async def cancel(self, remote_job_id: str) -> None:
        """
        Mark the future as cancelled (unblocks wait_result) and
        try to reach the service cancel endpoint as best-effort.
        Note: the thread running _blocking_call cannot be interrupted,
        but the result will be discarded and the service is notified.
        """
        future = self._futures.pop(remote_job_id, None)
        if future and not future.done():
            future.cancel()

        try:
            cancel_path = self._paths["cancel"].format(job_id=remote_job_id)
            await asyncio.to_thread(
                httpx.delete,
                f"{self._endpoint}{cancel_path}",
                timeout=5.0,
            )
            log.info("Cancel signal sent for job %s", remote_job_id)
        except Exception as exc:
            log.warning("Cancel request failed for job %s: %s", remote_job_id, exc)

    async def health_check(self) -> bool:
        try:
            resp = await asyncio.to_thread(
                httpx.get,
                f"{self._endpoint}{self._paths['health']}",
                timeout=5.0,
            )
            return resp.status_code == 200
        except Exception:
            return False
