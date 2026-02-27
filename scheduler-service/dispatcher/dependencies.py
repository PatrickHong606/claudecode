from .services.worker_registry import WorkerRegistry

_registry: WorkerRegistry = None


def set_registry(registry: WorkerRegistry):
    global _registry
    _registry = registry


def get_registry() -> WorkerRegistry:
    return _registry
