from contextlib import contextmanager
from dataclasses import dataclass
from collections.abc import Iterator

import psycopg

from ..context import ProjectContext
from ..repositories.admin_repository import AdminRepository


@dataclass(frozen=True)
class DatabaseState:
    database: str
    can_manage: bool
    projects: int
    tables: list[tuple[str, str]]

    @property
    def confirmation(self) -> str:
        return f"EXCLUIR {self.database}"


class AdminService:
    def __init__(self, connection: psycopg.Connection) -> None:
        self.connection = connection
        self.repository = AdminRepository(connection)

    @contextmanager
    def operation(self) -> Iterator[None]:
        try:
            with self.connection.transaction():
                _, allowed = self.repository.identity()
                if not allowed:
                    raise PermissionError("A administração exige o proprietário do banco ou um superusuário PostgreSQL.")
                self.repository.lock()
                yield
        except psycopg.errors.DependentObjectsStillExist as exc:
            raise ValueError("Existem objetos externos dependentes das tabelas ou schemas. A remoção foi desfeita integralmente.") from exc

    def state(self) -> DatabaseState:
        with self.connection.transaction():
            database, allowed = self.repository.identity()
            return DatabaseState(database, allowed, len(self.repository.projects()) if allowed else 0,
                                 self.repository.known_tables() if allowed else [])

    def setup(self) -> DatabaseState:
        with self.operation():
            self.repository.setup()
        return self.state()

    def seed(self, context: ProjectContext | None = None) -> tuple[ProjectContext, int]:
        from .demo_service import DemoService
        from .development_data_service import DevelopmentDataService
        with self.operation():
            self.repository.setup()
            target = context or DemoService(self.connection).demo_project()
            result = DevelopmentDataService(self.connection, target).populate(replace_legacy=True)
            return target, result["tasks_added"]

    def drop_all(self, confirmation: str) -> int:
        with self.operation():
            database, _ = self.repository.identity()
            if confirmation != f"EXCLUIR {database}":
                raise ValueError(f"Para confirmar a remoção de todas as tabelas, digite exatamente: EXCLUIR {database}")
            return self.repository.drop_all()
