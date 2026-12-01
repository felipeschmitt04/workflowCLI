from dataclasses import dataclass
from datetime import datetime

from .task import Task, TaskLabel


@dataclass(frozen=True)
class TaskComment:
    id: int
    text: str
    author_id: int
    author_name: str
    created_at: datetime


@dataclass(frozen=True)
class TaskDependency:
    blocker_id: int
    blocked_id: int


@dataclass(frozen=True)
class TaskDetails:
    task: Task
    author_id: int
    comments: list[TaskComment]
    labels: list[TaskLabel]
    available_labels: list[TaskLabel]
    dependencies: list[TaskDependency]
    project_tasks: list[Task]
