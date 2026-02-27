"""
HeartbeatService: reports worker status and capabilities to the Dispatcher every 10s.
"""
import asyncio
import logging
import socket

import httpx

from shared.schemas import HeartbeatPayload, WorkerCapabilityDetail

log = logging.getLogger(__name__)

HEARTBEAT_INTERVAL = 10


class HeartbeatService:
    def __init__(self, config: dict, executor, health_monitor, dispatcher_url: str):
        self._config = config
        self._executor = executor          # TaskExecutor (for live counts)
        self._health_monitor = health_monitor  # LocalHealthMonitor
        self._dispatcher_url = dispatcher_url.rstrip("/")
        self._worker_id = config["worker_id"]
        self._api_base_url = config.get("api_base_url", "")
        self._client = httpx.AsyncClient(timeout=5.0)
        self._task: asyncio.Task | None = None

    def start(self):
        self._task = asyncio.create_task(self._loop())

    async def stop(self):
        if self._task:
            self._task.cancel()
        await self._client.aclose()

    async def _loop(self):
        # Register once on startup
        await self._send(endpoint="register")
        while True:
            await asyncio.sleep(HEARTBEAT_INTERVAL)
            await self._send(endpoint=f"{self._worker_id}/heartbeat")

    async def _send(self, endpoint: str):
        payload = self._build_payload()
        try:
            resp = await self._client.request(
                "POST" if endpoint == "register" else "PUT",
                f"{self._dispatcher_url}/api/workers/{endpoint}",
                json=payload.model_dump(),
            )
            resp.raise_for_status()
        except Exception as exc:
            log.warning("Heartbeat failed: %s", exc)

    def _build_payload(self) -> HeartbeatPayload:
        current_count = self._executor.current_task_count
        max_concurrent = self._config.get("capacity", {}).get("max_concurrent_tasks", 3)

        capabilities: dict[str, WorkerCapabilityDetail] = {}
        for module_name, mcfg in self._config.get("modules", {}).items():
            if not mcfg.get("enabled", False):
                continue
            module_max = mcfg.get("max_concurrent", 1)
            module_current = self._executor.module_current_count(module_name)
            is_available = self._health_monitor.is_available(module_name)
            capabilities[module_name] = WorkerCapabilityDetail(
                enabled=True,
                available=is_available,
                max_concurrent=module_max,
                current=module_current,
            )

        return HeartbeatPayload(
            worker_id=self._worker_id,
            hostname=socket.gethostname(),
            api_base_url=self._api_base_url,
            status="idle" if current_count == 0 else "busy",
            current_task_count=current_count,
            max_concurrent=max_concurrent,
            capabilities=capabilities,
        )
