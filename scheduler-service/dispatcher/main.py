import os
from contextlib import asynccontextmanager

from fastapi import FastAPI

from shared.database import create_tables, get_session_factory, init_db
from .dependencies import set_registry
from .routers import registry as registry_router
from .services.dispatcher_service import DispatcherService
from .services.worker_registry import WorkerRegistry

_dispatcher: DispatcherService = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _dispatcher
    db_url = os.environ["DATABASE_URL"]
    init_db(db_url)
    await create_tables()

    sf = get_session_factory()
    worker_registry = WorkerRegistry(sf)
    set_registry(worker_registry)

    _dispatcher = DispatcherService(sf, worker_registry)
    await _dispatcher.start()

    yield

    await _dispatcher.stop()


app = FastAPI(title="Dispatcher", lifespan=lifespan)
app.include_router(registry_router.router, prefix="/api")


@app.get("/health")
async def health():
    return {"status": "ok"}
