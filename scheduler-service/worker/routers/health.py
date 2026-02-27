from fastapi import APIRouter, Depends

from ..dependencies import get_executor, get_health_monitor, get_config_manager

router = APIRouter(tags=["Health"])


@router.get("/health")
async def health(
    executor=Depends(get_executor),
    health_monitor=Depends(get_health_monitor),
    config_manager=Depends(get_config_manager),
):
    cfg = config_manager.config
    modules_status = {
        name: health_monitor.is_available(name)
        for name in cfg.get("modules", {})
        if cfg["modules"][name].get("enabled")
    }
    return {
        "worker_id": cfg.get("worker_id"),
        "enabled": cfg.get("enabled", True),
        "current_tasks": executor.current_task_count,
        "modules": modules_status,
    }
