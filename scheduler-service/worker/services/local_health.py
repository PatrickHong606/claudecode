"""
LocalHealthMonitor: periodically health-checks every enabled module's local service.

When a service goes down:
  - Marks the module as unavailable in-memory
  - Triggers an immediate capability update to the Dispatcher

When a service recovers:
  - Re-marks as available and notifies Dispatcher
"""
import asyncio
import logging

import httpx

from ..adapters.registry import AdapterRegistry

log = logging.getLogger(__name__)

CHECK_INTERVAL_SECONDS = 30


class LocalHealthMonitor:
    def __init__(
        self,
        config: dict,
        adapter_registry: AdapterRegistry,
        dispatcher_notifier,   # HeartbeatService (injected after construction)
    ):
        self._config = config
        self._registry = adapter_registry
        self._notifier = dispatcher_notifier
        # module_name → True (healthy) / False (unhealthy)
        self._availability: dict[str, bool] = {
            name: True for name in adapter_registry.all_names()
        }
        self._task: asyncio.Task | None = None

    def set_notifier(self, notifier):
        """Late injection to break circular dependency."""
        self._notifier = notifier

    def is_available(self, module_name: str) -> bool:
        return self._availability.get(module_name, False)

    def start(self):
        self._task = asyncio.create_task(self._loop())

    async def stop(self):
        if self._task:
            self._task.cancel()

    async def _loop(self):
        while True:
            await asyncio.sleep(CHECK_INTERVAL_SECONDS)
            await self._check_all()

    async def _check_all(self):
        changed = False
        for module_name in self._registry.all_names():
            adapter = self._registry.get(module_name)
            healthy = await adapter.health_check()
            prev = self._availability.get(module_name, True)
            if healthy != prev:
                self._availability[module_name] = healthy
                changed = True
                status = "recovered" if healthy else "went DOWN"
                log.warning("Module '%s' %s", module_name, status)

        if changed and self._notifier:
            # Trigger an out-of-cycle heartbeat so Dispatcher gets updated immediately
            await self._notifier._send(
                endpoint=f"{self._config['worker_id']}/heartbeat"
            )
