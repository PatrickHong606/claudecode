import uuid
from datetime import datetime

from sqlalchemy import Boolean, Column, ForeignKey, Integer, Unicode, UnicodeText
from sqlalchemy.dialects.mssql import DATETIME2, UNIQUEIDENTIFIER
from sqlalchemy.orm import DeclarativeBase, relationship
from sqlalchemy.types import JSON


class Base(DeclarativeBase):
    pass


class Schedule(Base):
    __tablename__ = "schedules"

    id = Column(UNIQUEIDENTIFIER, primary_key=True, default=lambda: str(uuid.uuid4()))
    name = Column(Unicode(255), nullable=False)
    description = Column(Unicode(1000))
    doc_source = Column(Unicode(2000), nullable=False)
    # once | interval | cron
    schedule_type = Column(Unicode(20), nullable=False)
    cron_expr = Column(Unicode(100))
    interval_seconds = Column(Integer)
    next_run_at = Column(DATETIME2)
    last_run_at = Column(DATETIME2)
    cleaner_module = Column(Unicode(100), nullable=False)
    # JSON: extra params passed to cleaner
    cleaner_config = Column(JSON)
    priority = Column(Integer, default=5)
    enabled = Column(Boolean, default=True)
    max_retries = Column(Integer, default=3)
    created_at = Column(DATETIME2, default=datetime.utcnow)
    updated_at = Column(DATETIME2, default=datetime.utcnow, onupdate=datetime.utcnow)

    tasks = relationship("Task", back_populates="schedule")


class Task(Base):
    __tablename__ = "tasks"

    id = Column(UNIQUEIDENTIFIER, primary_key=True, default=lambda: str(uuid.uuid4()))
    schedule_id = Column(UNIQUEIDENTIFIER, ForeignKey("schedules.id"), nullable=False)
    # pending | dispatched | running | completed | failed | timeout | cancelled
    status = Column(Unicode(20), nullable=False, default="pending")
    priority = Column(Integer, default=5)
    attempt_count = Column(Integer, default=0)
    max_retries = Column(Integer, default=3)
    assigned_worker_id = Column(Unicode(100))
    error_message = Column(UnicodeText)
    result_summary = Column(JSON)
    created_at = Column(DATETIME2, default=datetime.utcnow)
    dispatched_at = Column(DATETIME2)
    started_at = Column(DATETIME2)
    completed_at = Column(DATETIME2)

    schedule = relationship("Schedule", back_populates="tasks")
    logs = relationship("ExecutionLog", back_populates="task")


class Worker(Base):
    __tablename__ = "workers"

    worker_id = Column(Unicode(100), primary_key=True)
    hostname = Column(Unicode(255))
    api_base_url = Column(Unicode(500))
    # idle | busy | offline
    status = Column(Unicode(20), default="offline")
    current_task_count = Column(Integer, default=0)
    max_concurrent = Column(Integer, default=3)
    # JSON: { module_name: { enabled, available, max_concurrent, current } }
    capabilities = Column(JSON)
    last_heartbeat_at = Column(DATETIME2)
    registered_at = Column(DATETIME2, default=datetime.utcnow)


class ExecutionLog(Base):
    __tablename__ = "execution_logs"

    id = Column(UNIQUEIDENTIFIER, primary_key=True, default=lambda: str(uuid.uuid4()))
    task_id = Column(UNIQUEIDENTIFIER, ForeignKey("tasks.id"), nullable=False)
    worker_id = Column(Unicode(100))
    # info | warning | error
    level = Column(Unicode(20))
    message = Column(UnicodeText)
    timestamp = Column(DATETIME2, default=datetime.utcnow)

    task = relationship("Task", back_populates="logs")
