import os
from contextlib import asynccontextmanager

from fastapi import FastAPI

from shared.database import create_tables, get_session_factory, init_db
from .adapters.registry import AdapterRegistry
from .dependencies import init_dependencies
from .routers import config_router, health, tasks
from .services.config_manager import ConfigManager
from .services.heartbeat import HeartbeatService
from .services.local_health import LocalHealthMonitor
from .services.task_executor import TaskExecutor


@asynccontextmanager
async def lifespan(app: FastAPI):
    # ── 1. Load config ────────────────────────────────────────────────────────
    config_path = os.environ.get("WORKER_CONFIG", "/app/config.yaml")
    config_manager = ConfigManager(config_path)
    config = config_manager.load()

    # ── 2. Init DB ────────────────────────────────────────────────────────────
    db_url = os.environ["DATABASE_URL"]
    init_db(db_url)
    await create_tables()
    sf = get_session_factory()

    # ── 3. Build adapter registry ─────────────────────────────────────────────
    adapter_registry = AdapterRegistry()
    adapter_registry.build_from_config(config.get("modules", {}))

    # ── 4. Build services (health monitor needs registry; heartbeat needs both)
    executor = TaskExecutor(config, adapter_registry, sf)

    health_monitor = LocalHealthMonitor(config, adapter_registry, notifier=None)

    dispatcher_url = os.environ["DISPATCHER_URL"]
    heartbeat = HeartbeatService(config, executor, health_monitor, dispatcher_url)

    # Late-inject notifier to break circular dependency
    health_monitor.set_notifier(heartbeat)

    # ── 5. Register all in DI container ───────────────────────────────────────
    init_dependencies(executor, health_monitor, heartbeat, config_manager, adapter_registry)

    # ── 6. Start background services ─────────────────────────────────────────
    health_monitor.start()
    heartbeat.start()

    yield

    # ── Shutdown ──────────────────────────────────────────────────────────────
    await heartbeat.stop()
    await health_monitor.stop()
    await adapter_registry.close_all()


app = FastAPI(title="Worker Agent", lifespan=lifespan)
app.include_router(tasks.router)
app.include_router(config_router.router)
app.include_router(health.router)
