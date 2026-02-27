"""
Standard interface that every local service adapter must implement.

Local services are expected to expose these HTTP endpoints
(paths are configurable per-module in config.yaml):

  GET  {health_path}               → 200 {"status": "ok"}  |  503 {"status": "down", "reason": "..."}
  POST {submit_path}               → 202 {"job_id": "<id>", "status": "accepted"}
    Body: {"job_id": "<uuid>", "payload": {...}}
  GET  {status_path}/{job_id}      → 200 {"job_id": "...", "status": "running|completed|failed",
                                           "progress": 0-100, "result": {...}, "error": "..."}
  DELETE {cancel_path}/{job_id}    → 204  (best-effort cleanup)
"""
from abc import ABC, abstractmethod


class BaseServiceAdapter(ABC):
    @abstractmethod
    async def submit(self, job_id: str, payload: dict) -> str:
        """
        Submit a job to the local service.
        Returns a remote_job_id that can be used for status/cancel.
        """

    @abstractmethod
    async def wait_result(self, remote_job_id: str) -> dict:
        """
        Block (async) until the job completes and return the result dict.
        Raises RuntimeError on failure.
        The caller wraps this in asyncio.timeout() — do NOT implement timeout here.
        """

    @abstractmethod
    async def cancel(self, remote_job_id: str) -> None:
        """
        Signal the local service to stop and clean up the job.
        Must be best-effort: never raise exceptions.
        Called by the executor when asyncio.TimeoutError is caught.
        """

    @abstractmethod
    async def health_check(self) -> bool:
        """
        Return True if the local service is reachable and healthy.
        Used by LocalHealthMonitor every 30 s.
        """
