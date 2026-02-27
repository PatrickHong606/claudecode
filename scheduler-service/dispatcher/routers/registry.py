from fastapi import APIRouter, Depends, Request

from shared.schemas import HeartbeatPayload
from ..dependencies import get_registry

router = APIRouter(prefix="/workers", tags=["Worker Registry"])


@router.post("/register", status_code=204)
async def register(payload: HeartbeatPayload, registry=Depends(get_registry)):
    await registry.register(payload)


@router.put("/{worker_id}/heartbeat", status_code=204)
async def heartbeat(worker_id: str, payload: HeartbeatPayload, registry=Depends(get_registry)):
    payload.worker_id = worker_id
    await registry.heartbeat(payload)


@router.put("/{worker_id}/capabilities", status_code=204)
async def update_capabilities(
    worker_id: str, capabilities: dict, registry=Depends(get_registry)
):
    await registry.update_capabilities(worker_id, capabilities)
