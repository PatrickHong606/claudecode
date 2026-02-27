from fastapi import APIRouter, Depends, HTTPException, Request

from shared.schemas import AssignResponse, TaskAssignment
from ..dependencies import get_executor, get_health_monitor

router = APIRouter(prefix="/tasks", tags=["Tasks"])


@router.post("/assign", response_model=AssignResponse)
async def assign_task(
    assignment: TaskAssignment,
    executor=Depends(get_executor),
    health_monitor=Depends(get_health_monitor),
):
    """
    Called by Dispatcher. Accepts task non-blocking if capacity allows.
    """
    module = assignment.cleaner_module

    if not health_monitor.is_available(module):
        return AssignResponse(accepted=False, reason=f"Module '{module}' is currently unavailable")

    accepted = executor.submit(assignment)
    if not accepted:
        return AssignResponse(accepted=False, reason=f"Module '{module}' is at max concurrency")

    return AssignResponse(accepted=True)
