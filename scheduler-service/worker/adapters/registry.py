"""
AdapterRegistry: builds and holds adapter instances from config.
"""
import logging

from .async_adapter import AsyncServiceAdapter
from .base import BaseServiceAdapter
from .sync_adapter import SyncServiceAdapter

log = logging.getLogger(__name__)

DEFAULT_PATHS = {
    "health": "/health",
    "submit": "/jobs",
    "status": "/jobs/{job_id}",
    "cancel": "/jobs/{job_id}",
}


class AdapterRegistry:
    def __init__(self):
        self._adapters: dict[str, BaseServiceAdapter] = {}

    def build_from_config(self, modules: dict):
        """
        modules: dict parsed from config.yaml  modules section.
        Only builds adapters for enabled modules.
        """
        for module_name, cfg in modules.items():
            if not cfg.get("enabled", False):
                continue
            paths = {**DEFAULT_PATHS, **cfg.get("paths", {})}
            adapter_type = cfg.get("adapter_type", "async")
            endpoint = cfg["endpoint"]
            timeout = cfg.get("timeout_seconds", 300)

            if adapter_type == "async":
                adapter = AsyncServiceAdapter(endpoint, paths, timeout)
            elif adapter_type == "sync":
                adapter = SyncServiceAdapter(endpoint, paths, timeout)
            else:
                log.warning("Unknown adapter_type '%s' for module '%s'", adapter_type, module_name)
                continue

            self._adapters[module_name] = adapter
            log.info("Registered adapter '%s' (%s) → %s", module_name, adapter_type, endpoint)

    def get(self, module_name: str) -> BaseServiceAdapter:
        adapter = self._adapters.get(module_name)
        if adapter is None:
            raise KeyError(f"No adapter registered for module '{module_name}'")
        return adapter

    def all_names(self) -> list[str]:
        return list(self._adapters.keys())

    async def close_all(self):
        for adapter in self._adapters.values():
            if hasattr(adapter, "aclose"):
                await adapter.aclose()
