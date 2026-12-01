from collections.abc import Iterator
from contextlib import contextmanager

import psycopg

from ..access import validate_access
from ..context import ProjectContext
from ..models.project import Project
from ..repositories.admin_repository import AdminRepository
from ..repositories.project_repository import ProjectRepository


class ProjectService:
    def __init__(self, connection: psycopg.Connection) -> None:
        self.connection = connection
        self.repository = ProjectRepository(connection)

    @contextmanager
    def operation(self, context: ProjectContext, *, write: bool = False, ddl: bool = False) -> Iterator[Project]:
        try:
            with self.connection.transaction():
                if ddl:
                    AdminRepository(self.connection).lock()
                validate_access(self.connection, context)
                project = self.repository.get(context, for_update=write)
                yield project
        except (psycopg.errors.DependentObjectsStillExist, psycopg.errors.ForeignKeyViolation) as exc:
            raise ValueError("Há objetos ou registros externos dependentes deste projeto. A exclusão foi desfeita integralmente.") from exc
        except psycopg.errors.InsufficientPrivilege as exc:
            raise PermissionError("O usuário PostgreSQL não tem permissão para esta operação no projeto.") from exc

    def list_projects(self) -> list[Project]:
        with self.connection.transaction():
            return self.repository.list_projects()

    def find(self, context: ProjectContext) -> Project | None:
        with self.connection.transaction():
            project = self.repository.find(context)
            if project is None:
                return None
            validate_access(self.connection, context)
            return project

    def find_by_root(self, root: str) -> Project | None:
        with self.connection.transaction():
            project = self.repository.find_by_root(root)
            if project is None:
                return None
            validate_access(self.connection, project.context)
            return project

    def get(self, context: ProjectContext) -> Project:
        with self.operation(context) as project:
            return project

    def update(self, context: ProjectContext, *, name: str, description: str | None) -> Project:
        name = name.strip()
        if not name or len(name) > 150 or "\n" in name or "\r" in name:
            raise ValueError("Informe um nome de projeto entre 1 e 150 caracteres, em uma única linha.")
        description = (description.strip() or None) if description is not None else None
        with self.operation(context, write=True):
            return self.repository.update(context, name, description)

    def delete(self, context: ProjectContext, confirmation: str) -> None:
        with self.operation(context, write=True, ddl=True) as project:
            if confirmation != project.confirmation:
                raise ValueError("Confirmação diferente do nome atual do projeto. Atualize a lista e confira o nome antes de excluir.")
            self.repository.delete(context)
