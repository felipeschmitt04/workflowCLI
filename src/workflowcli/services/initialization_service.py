from dataclasses import dataclass
from pathlib import Path

import psycopg

from ..access import validate_access
from ..context import ProjectContext, validate_schema
from ..repositories.admin_repository import AdminRepository
from ..repositories.participant_repository import ParticipantRepository
from ..repositories.project_repository import ProjectRepository
from .admin_service import AdminService
from .participant_service import ParticipantService


@dataclass(frozen=True)
class InitializationResult:
    context: ProjectContext
    project_name: str
    replace_marker: bool


class InitializationService:
    """Create or recover a project while keeping persistence outside the CLI."""

    def __init__(self, connection: psycopg.Connection) -> None:
        self.connection = connection
        self.admin = AdminRepository(connection)
        self.participants = ParticipantRepository(connection)
        self.projects = ProjectRepository(connection)

    def ensure_catalog(self) -> None:
        if not self.admin.catalog_exists():
            AdminService(self.connection).setup()

    def create_project(
        self,
        *,
        root: Path,
        project_name: str,
        schema: str,
        participant_name: str,
        participant_email: str,
        participant_username: str,
        role: str,
        description: str | None,
        existing_context: ProjectContext | None = None,
    ) -> InitializationResult:
        root = root.resolve()
        if not root.is_dir():
            raise ValueError("A pasta raiz deve existir e ser um diretório.")
        validate_schema(schema)
        project_name = project_name.strip()
        if not project_name or len(project_name) > 150 or "\n" in project_name or "\r" in project_name:
            raise ValueError("Informe um nome de projeto entre 1 e 150 caracteres, em uma única linha.")
        participant_name, participant_email, participant_username = ParticipantService.normalize(
            participant_name,
            participant_email,
            participant_username,
        )
        ParticipantService.validate_role(role)
        description = (description.strip() or None) if description is not None else None

        self.ensure_catalog()
        with self.connection.transaction():
            if self.projects.find_by_root(str(root)) is not None:
                raise RuntimeError(
                    "Esta pasta já possui um projeto no banco. "
                    f'Use workflowcli recover --root "{root}" para recuperar seu marcador.'
                )
            replace_marker = existing_context is not None and not self.projects.exists(existing_context)
            participant_id = self.participants.upsert_current_identity(
                participant_name,
                participant_email,
                participant_username,
            )
            project = self.projects.create(
                name=project_name,
                schema=schema,
                root=str(root),
                description=description,
            )
            self.participants.add_membership(participant_id, project.id, role)
            self.projects.provision(project.context)
        return InitializationResult(project.context, project.name, replace_marker)

    def recover_project(
        self,
        root: Path,
        existing_context: ProjectContext | None = None,
    ) -> InitializationResult:
        root = root.resolve()
        if not root.is_dir():
            raise ValueError("A pasta raiz deve existir e ser um diretório.")
        with self.connection.transaction():
            project = self.projects.find_by_root(str(root))
            if project is None:
                raise RuntimeError("Nenhum projeto cadastrado para esta pasta.")
            validate_access(self.connection, project.context)
            replace_marker = existing_context is not None and not self.projects.exists(existing_context)
        return InitializationResult(project.context, project.name, replace_marker)
