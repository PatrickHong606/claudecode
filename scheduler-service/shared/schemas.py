from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


# ─── Schedule ────────────────────────────────────────────────────────────────

class ScheduleCreate(BaseModel):
    name: str
    description: Optional[str] = None
    doc_source: str
    schedule_type: Literal["once", "interval", "cron"]
    cron_expr: Optional[str] = None
    interval_seconds: Optional[int] = None
    cleaner_module: str
    cleaner_config: Optional[dict[str, Any]] = None
    priority: int = Field(default=5, ge=1, le=10)
    enabled: bool = True
    max_retries: int = Field(default=3, ge=0)


class ScheduleUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    doc_source: Optional[str] = None
    schedule_type: Optional[Literal["once", "interval", "cron"]] = None
    cron_expr: Optional[str] = None
    interval_seconds: Optional[int] = None
    cleaner_module: Optional[str] = None
    cleaner_config: Optional[dict[str, Any]] = None
    priority: Optional[int] = Field(default=None, ge=1, le=10)
    enabled: Optional[bool] = None
    max_retries: Optional[int] = None


class ScheduleRead(BaseModel):
    id: str
    name: str
    description: Optional[str]
    doc_source: str
    schedule_type: str
    cron_expr: Optional[str]
    interval_seconds: Optional[int]
    next_run_at: Optional[datetime]
    last_run_at: Optional[datetime]
    cleaner_module: str
    cleaner_config: Optional[dict[str, Any]]
    priority: int
    enabled: bool
    max_retries: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# ─── Task ─────────────────────────────────────────────────────────────────────

TaskStatus = Literal[
    "pending", "dispatched", "running", "completed", "failed", "timeout", "cancelled"
]


class TaskRead(BaseModel):
    id: str
    schedule_id: str
    status: str
    priority: int
    attempt_count: int
    max_retries: int
    assigned_worker_id: Optional[str]
    error_message: Optional[str]
    result_summary: Optional[dict[str, Any]]
    created_at: datetime
    dispatched_at: Optional[datetime]
    started_at: Optional[datetime]
    completed_at: Optional[datetime]

    model_config = {"from_attributes": True}


# ─── Worker ──────────────────────────────────────────────────────────────────

class WorkerCapabilityDetail(BaseModel):
    enabled: bool
    available: bool        # health-check driven
    max_concurrent: int
    current: int


class WorkerRead(BaseModel):
    worker_id: str
    hostname: str
    api_base_url: str
    status: str
    current_task_count: int
    max_concurrent: int
    capabilities: dict[str, WorkerCapabilityDetail]
    last_heartbeat_at: Optional[datetime]
    registered_at: datetime

    model_config = {"from_attributes": True}


# ─── Heartbeat (Worker → Dispatcher) ─────────────────────────────────────────

class HeartbeatPayload(BaseModel):
    worker_id: str
    hostname: str
    api_base_url: str
    status: Literal["idle", "busy"]
    current_task_count: int
    max_concurrent: int
    capabilities: dict[str, WorkerCapabilityDetail]


# ─── Task Assignment (Dispatcher → Worker) ───────────────────────────────────

class TaskAssignment(BaseModel):
    task_id: str
    schedule_id: str
    cleaner_module: str
    payload: dict[str, Any]          # doc_source + cleaner_config merged
    priority: int


class AssignResponse(BaseModel):
    accepted: bool
    reason: Optional[str] = None


# ─── Execution Log ───────────────────────────────────────────────────────────

class LogEntry(BaseModel):
    task_id: str
    worker_id: str
    level: Literal["info", "warning", "error"]
    message: str
    timestamp: datetime

    model_config = {"from_attributes": True}
