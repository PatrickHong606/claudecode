"""
ConfigManager: loads config.yaml, supports in-memory updates + file persistence.
Changes propagate to AdapterRegistry and HeartbeatService.
"""
import asyncio
import logging
from pathlib import Path

import yaml

log = logging.getLogger(__name__)


class ConfigManager:
    def __init__(self, config_path: str):
        self._path = Path(config_path)
        self._config: dict = {}
        self._lock = asyncio.Lock()

    def load(self) -> dict:
        self._config = yaml.safe_load(self._path.read_text(encoding="utf-8"))
        return self._config

    @property
    def config(self) -> dict:
        return self._config

    async def update_module(self, module_name: str, patch: dict) -> dict:
        """
        Partially update a module's config. Returns the new module config.
        Persists to disk immediately.
        """
        async with self._lock:
            if module_name not in self._config.get("modules", {}):
                raise KeyError(f"Module '{module_name}' not in config")
            self._config["modules"][module_name].update(patch)
            await self._persist()
            return self._config["modules"][module_name]

    async def set_worker_enabled(self, enabled: bool):
        async with self._lock:
            self._config["enabled"] = enabled
            await self._persist()

    async def _persist(self):
        loop = asyncio.get_running_loop()
        content = yaml.dump(self._config, allow_unicode=True, default_flow_style=False)
        await loop.run_in_executor(
            None, self._path.write_text, content, "utf-8"
        )
        log.info("Config persisted to %s", self._path)
