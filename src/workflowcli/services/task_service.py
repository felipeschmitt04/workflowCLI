from __future__ import annotations

from datetime import date

import psycopg

from ..access import validate_access
from ..context import ProjectContext
from ..models.task import Task
from ..repositories.task_repository import TaskRepository


class TaskService:
    def __init__(
        self,
        connection: psycopg.Connection,
        context: ProjectContext,
    ) -> None:
        self.connection = connection
        self.context = context
        self.repository = TaskRepository(connection, context.schema)
        self.project_id = context.project_id

    def list_tasks(self) -> list[Task]:
        try:
            with self.connection.transaction():
                validate_access(self.connection, self.context)
                return self.repository.list_tasks(self.project_id)
        except psycopg.errors.UndefinedColumn as exc:
            raise RuntimeError("A estrutura do banco está desatualizada. Execute a atualização descrita no README.") from exc

    def task_choices(self) -> tuple[list[tuple[str, int]], list[tuple[str, int]]]:
        with self.connection.transaction():
            validate_access(self.connection, self.context)
            return self.repository.task_choices()

    def create_task(
        self,
        *,
        title: str,
        status_id: int,
        priority_id: int,
        description: str | None = None,
        due_date: date | None = None,
        category_id: int | None = None,
        checkpoint_id: int | None = None,
        responsible_id: int | None = None,
    ) -> Task:
        normalized_title = title.strip()
        if not normalized_title or len(normalized_title) > 200:
            raise ValueError("O título deve ter entre 1 e 200 caracteres.")

        with self.connection.transaction():
            validate_access(self.connection, self.context)
            return self.repository.create_task(
                project_id=self.project_id,
                title=normalized_title,
                description=description,
                due_date=due_date,
                status_id=status_id,
                priority_id=priority_id,
                category_id=category_id,
                checkpoint_id=checkpoint_id,
                responsible_id=responsible_id,
            )

    def update_task(
        self,
        *,
        task_id: int,
        title: str,
        status_id: int,
        priority_id: int,
        description: str | None = None,
        due_date: date | None = None,
        category_id: int | None = None,
        checkpoint_id: int | None = None,
        responsible_id: int | None = None,
    ) -> Task:
        normalized_title = title.strip()
        if not normalized_title or len(normalized_title) > 200:
            raise ValueError("O título deve ter entre 1 e 200 caracteres.")

        with self.connection.transaction():
            validate_access(self.connection, self.context)
            self.repository.ensure_completion_allowed(
                task_id=task_id,
                project_id=self.project_id,
                status_id=status_id,
            )
            return self.repository.update_task(
                task_id=task_id,
                project_id=self.project_id,
                title=normalized_title,
                description=description,
                due_date=due_date,
                status_id=status_id,
                priority_id=priority_id,
                category_id=category_id,
                checkpoint_id=checkpoint_id,
                responsible_id=responsible_id,
            )

    def change_status(self, task_id: int, status_id: int) -> Task:
        with self.connection.transaction():
            validate_access(self.connection, self.context)
            self.repository.ensure_completion_allowed(
                task_id=task_id,
                project_id=self.project_id,
                status_id=status_id,
            )
            return self.repository.update_status(
                task_id=task_id,
                project_id=self.project_id,
                status_id=status_id,
            )

    def delete_task(self, task_id: int) -> None:
        with self.connection.transaction():
            validate_access(self.connection, self.context)
            self.repository.delete_task(
                task_id=task_id,
                project_id=self.project_id,
            )
