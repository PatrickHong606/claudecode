import os
from contextlib import asynccontextmanager

from fastapi import FastAPI

from shared.database import create_tables, init_db
from .routers import schedules, tasks, workers
from .services.trigger import TriggerService

_trigger: TriggerService = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _trigger
    db_url = os.environ["DATABASE_URL"]
    init_db(db_url)
    await create_tables()

    from shared.database import get_session_factory
    _trigger = TriggerService(get_session_factory())
    _trigger.start()

    yield

    _trigger.stop()


app = FastAPI(title="Scheduler API", lifespan=lifespan)

app.include_router(schedules.router, prefix="/api")
app.include_router(tasks.router, prefix="/api")
app.include_router(workers.router, prefix="/api")


@app.get("/health")
async def health():
    return {"status": "ok"}
