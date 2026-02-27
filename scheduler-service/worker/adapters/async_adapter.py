"""
AsyncServiceAdapter: for local services that accept a job and return immediately
with a job_id, then expose a status poll endpoint.

Flow:
  POST /jobs → {job_id}
  GET  /jobs/{job_id} → polling until completed/failed
  DELETE /jobs/{job_id} → cancel/cleanup on timeout
"""
import asyncio
import logging

import httpx

from .base import BaseServiceAdapter

log = logging.getLogger(__name__)

POLL_INTERVAL_SECONDS = 2


class AsyncServiceAdapter(BaseServiceAdapter):
    def __init__(self, endpoint: str, paths: dict, timeout_seconds: int = 300):
        self._endpoint = endpoint.rstrip("/")
        self._paths = paths  # keys: health, submit, status, cancel
        self._timeout_seconds = timeout_seconds
        self._client = httpx.AsyncClient(base_url=self._endpoint, timeout=30.0)

    async def submit(self, job_id: str, payload: dict) -> str:
        resp = await self._client.post(
            self._paths["submit"],
            json={"job_id": job_id, "payload": payload},
        )
        resp.raise_for_status()
        data = resp.json()
        # Service may echo back its own job_id or use ours
        return data.get("job_id", job_id)

    async def wait_result(self, remote_job_id: str) -> dict:
        status_path = self._paths["status"].format(job_id=remote_job_id)
        while True:
            resp = await self._client.get(status_path)
            resp.raise_for_status()
            data = resp.json()

            match data.get("status"):
                case "completed":
                    return data.get("result", {})
                case "failed":
                    raise RuntimeError(data.get("error", "Local service reported failure"))
                case _:
                    # running / queued / etc.
                    log.debug(
                        "Job %s status=%s progress=%s%%",
                        remote_job_id,
                        data.get("status"),
                        data.get("progress", "?"),
                    )
            await asyncio.sleep(POLL_INTERVAL_SECONDS)

    async def cancel(self, remote_job_id: str) -> None:
        cancel_path = self._paths["cancel"].format(job_id=remote_job_id)
        try:
            await self._client.delete(cancel_path)
            log.info("Cancel sent for job %s", remote_job_id)
        except Exception as exc:
            log.warning("Cancel request failed for job %s: %s", remote_job_id, exc)

    async def health_check(self) -> bool:
        try:
            resp = await self._client.get(self._paths["health"], timeout=5.0)
            return resp.status_code == 200
        except Exception:
            return False

    async def aclose(self):
        await self._client.aclose()
