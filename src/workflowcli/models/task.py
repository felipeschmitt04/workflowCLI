from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime


@dataclass(frozen=True)
class TaskLabel:
    id: int
    name: str
    color: str | None


@dataclass(frozen=True)
class Task:
    id: int
    title: str
    description: str | None
    created_at: datetime
    due_date: date | None
    completed_at: datetime | None
    status_id: int
    status_name: str
    priority_id: int
    priority_name: str
    category_id: int | None
    checkpoint_id: int | None
    responsible_id: int | None
    responsible_name: str | None
    project_id: int
    status_stage: str = "pending"
    category_name: str | None = None
    checkpoint_name: str | None = None
    labels: tuple[TaskLabel, ...] = ()
    assigned_to_current_user: bool = False
