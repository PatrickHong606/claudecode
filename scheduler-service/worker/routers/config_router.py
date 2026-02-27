"""
Remote config management API.
Secured by X-Worker-API-Key header matching config.api_key.
"""
from fastapi import APIRouter, Depends, Header, HTTPException

from ..dependencies import get_config_manager, get_adapter_registry, get_heartbeat

router = APIRouter(prefix="/config", tags=["Config"])


def _check_api_key(x_worker_api_key: str = Header(...), config_manager=Depends(get_config_manager)):
    expected = config_manager.config.get("api_key", "")
    if not expected or x_worker_api_key != expected:
        raise HTTPException(403, "Invalid API key")


@router.get("/", dependencies=[Depends(_check_api_key)])
async def get_config(config_manager=Depends(get_config_manager)):
    return config_manager.config


@router.patch(
    "/modules/{module_name}",
    dependencies=[Depends(_check_api_key)],
)
async def update_module_config(
    module_name: str,
    patch: dict,
    config_manager=Depends(get_config_manager),
    adapter_registry=Depends(get_adapter_registry),
    heartbeat=Depends(get_heartbeat),
):
    """
    Partially update module config (e.g. enabled, max_concurrent).
    Rebuilds the adapter registry and sends an immediate heartbeat.
    """
    try:
        new_module_cfg = await config_manager.update_module(module_name, patch)
    except KeyError as e:
        raise HTTPException(404, str(e))

    # Rebuild adapters with new config
    adapter_registry.build_from_config(config_manager.config.get("modules", {}))

    # Notify dispatcher immediately
    await heartbeat._send(endpoint=f"{config_manager.config['worker_id']}/heartbeat")

    return new_module_cfg


@router.put(
    "/enabled",
    dependencies=[Depends(_check_api_key)],
    status_code=204,
)
async def set_worker_enabled(
    body: dict,
    config_manager=Depends(get_config_manager),
    heartbeat=Depends(get_heartbeat),
):
    enabled = body.get("enabled")
    if enabled is None:
        raise HTTPException(400, "Missing 'enabled' field")
    await config_manager.set_worker_enabled(bool(enabled))
    await heartbeat._send(endpoint=f"{config_manager.config['worker_id']}/heartbeat")
