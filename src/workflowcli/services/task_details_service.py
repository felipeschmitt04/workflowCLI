from collections.abc import Iterator
from contextlib import contextmanager

import psycopg

from ..access import validate_access
from ..context import ProjectContext
from ..models.task import Task
from ..models.task_details import TaskDependency, TaskDetails
from ..repositories.task_details_repository import TaskDetailsRepository
from ..repositories.task_repository import TaskRepository


class TaskDetailsService:
    def __init__(self, connection: psycopg.Connection, context: ProjectContext) -> None:
        self.connection = connection
        self.context = context
        self.repository = TaskDetailsRepository(connection, context.schema)
        self.tasks = TaskRepository(connection, context.schema)

    @contextmanager
    def operation(self, task_id: int) -> Iterator[Task]:
        try:
            with self.connection.transaction():
                validate_access(self.connection, self.context)
                yield self.tasks.get_task(task_id=task_id, project_id=self.context.project_id)
        except psycopg.errors.UniqueViolation as exc:
            raise ValueError("Essa label ou dependência já está associada à tarefa.") from exc
        except psycopg.errors.ForeignKeyViolation as exc:
            raise ValueError("Uma referência foi removida. Atualize os detalhes e tente novamente.") from exc
        except psycopg.errors.CheckViolation as exc:
            raise ValueError(
                "A dependência não pode apontar para a própria tarefa, criar um ciclo "
                "nem deixar uma tarefa concluída bloqueada por outra ainda aberta."
            ) from exc

    def details(self, task_id: int) -> TaskDetails:
        with self.operation(task_id) as task:
            labels, available = self.repository.list_labels(task_id)
            return TaskDetails(task, self.repository.current_author(self.context.project_id),
                               self.repository.list_comments(task_id, self.context.project_id), labels, available,
                               self.repository.list_dependencies(task_id), self.tasks.list_tasks(self.context.project_id))

    def save_comment(self, task_id: int, text: str, comment_id: int | None = None) -> None:
        text = text.strip()
        if not text or len(text) > 20000:
            raise ValueError("O comentário deve ter entre 1 e 20000 caracteres.")
        with self.operation(task_id):
            author_id = self.repository.current_author(self.context.project_id)
            self.repository.save_comment(task_id, self.context.project_id, author_id, text, comment_id)

    def delete_comment(self, task_id: int, comment_id: int) -> None:
        with self.operation(task_id):
            author_id = self.repository.current_author(self.context.project_id)
            self.repository.delete_comment(task_id, self.context.project_id, author_id, comment_id)

    def save_label(self, task_id: int, label_id: int, previous_id: int | None = None) -> None:
        with self.operation(task_id):
            self.repository.save_label(task_id, label_id, previous_id)

    def delete_label(self, task_id: int, label_id: int) -> None:
        with self.operation(task_id):
            self.repository.delete_label(task_id, label_id)

    def save_dependency(self, task_id: int, other_id: int, direction: str, previous: TaskDependency | None = None) -> None:
        if direction not in {"incoming", "outgoing"}:
            raise ValueError("Escolha o sentido da dependência.")
        if other_id == task_id:
            raise ValueError("Uma tarefa não pode bloquear a si mesma.")
        if previous and task_id not in {previous.blocker_id, previous.blocked_id}:
            raise ValueError("A dependência não pertence à tarefa atual.")
        with self.operation(task_id) as task:
            self.repository.require_dependency_guard()
            other = self.tasks.get_task(task_id=other_id, project_id=self.context.project_id)
            blocker, blocked = (other_id, task_id) if direction == "incoming" else (task_id, other_id)
            blocker_task, blocked_task = (other, task) if direction == "incoming" else (task, other)
            if blocker_task.status_stage != "done" and blocked_task.status_stage == "done":
                raise ValueError(
                    "Uma tarefa concluída não pode depender de uma tarefa ainda não concluída."
                )
            self.repository.save_dependency(blocker, blocked, previous)

    def delete_dependency(self, task_id: int, dependency: TaskDependency) -> None:
        if task_id not in {dependency.blocker_id, dependency.blocked_id}:
            raise ValueError("A dependência não pertence à tarefa atual.")
        with self.operation(task_id):
            self.repository.delete_dependency(dependency)
