"""
Singleton holders for Worker app dependencies.
Set during lifespan startup; injected via FastAPI Depends.
"""
from .adapters.registry import AdapterRegistry
from .services.config_manager import ConfigManager
from .services.heartbeat import HeartbeatService
from .services.local_health import LocalHealthMonitor
from .services.task_executor import TaskExecutor

_executor: TaskExecutor = None
_health_monitor: LocalHealthMonitor = None
_heartbeat: HeartbeatService = None
_config_manager: ConfigManager = None
_adapter_registry: AdapterRegistry = None


def init_dependencies(
    executor: TaskExecutor,
    health_monitor: LocalHealthMonitor,
    heartbeat: HeartbeatService,
    config_manager: ConfigManager,
    adapter_registry: AdapterRegistry,
):
    global _executor, _health_monitor, _heartbeat, _config_manager, _adapter_registry
    _executor = executor
    _health_monitor = health_monitor
    _heartbeat = heartbeat
    _config_manager = config_manager
    _adapter_registry = adapter_registry


def get_executor() -> TaskExecutor:
    return _executor

def get_health_monitor() -> LocalHealthMonitor:
    return _health_monitor

def get_heartbeat() -> HeartbeatService:
    return _heartbeat

def get_config_manager() -> ConfigManager:
    return _config_manager

def get_adapter_registry() -> AdapterRegistry:
    return _adapter_registry
