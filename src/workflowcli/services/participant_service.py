from contextlib import contextmanager
from collections.abc import Iterator
import re

import psycopg

from ..access import validate_access
from ..context import ProjectContext
from ..repositories.participant_repository import ParticipantRepository

ROLES = (("Gestor", "gestor"), ("Desenvolvedor", "desenvolvedor"), ("Colaborador", "colaborador"))

class ParticipantService:
    def __init__(
        self,
        connection: psycopg.Connection,
        context: ProjectContext,
    ) -> None:
        self.connection = connection
        self.context = context
        self.repository = ParticipantRepository(connection)

    def list_project_members(
        self,
    ) -> list[tuple[int, str, str, str]]:
        with self._operation():
            return self.repository.list_project_members(self.context.project_id)

    @contextmanager
    def _operation(self) -> Iterator[None]:
        try:
            with self.connection.transaction():
                validate_access(self.connection, self.context)
                yield
        except psycopg.errors.UniqueViolation as exc:
            raise ValueError("E-mail ou nome de usuário já cadastrado, ou participante já vinculado ao projeto.") from exc
        except psycopg.errors.ForeignKeyViolation as exc:
            raise ValueError(
                "A operação foi impedida por vínculos existentes. Para remover da equipe, "
                "reavalie tarefas atribuídas e comentários; para excluir o cadastro, remova "
                "antes os vínculos com todos os projetos. Nenhum dado foi removido."
            ) from exc

    @staticmethod
    def validate_role(role: str) -> None:
        if role not in {value for _, value in ROLES}:
            raise ValueError("Escolha um papel válido para o projeto.")

    @staticmethod
    def normalize(name: str, email: str, username: str) -> tuple[str, str, str]:
        name, email, username = name.strip(), email.strip(), username.strip()
        if not name or len(name) > 100:
            raise ValueError("O nome deve ter entre 1 e 100 caracteres.")
        if len(email) > 100 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            raise ValueError("Informe um e-mail válido com até 100 caracteres.")
        if not username or len(username) > 50 or re.search(r"\s", username):
            raise ValueError("O nome de usuário deve ter até 50 caracteres, sem espaços.")
        return name, email, username

    def list_catalog(self) -> list[tuple[int, str, str, str]]:
        with self._operation():
            return self.repository.list_catalog()

    def list_available(self) -> list[tuple[int, str, str, str]]:
        with self._operation():
            return self.repository.list_available(self.context.project_id)

    def get_participant(self, participant_id: int) -> tuple[int, str, str, str]:
        with self._operation():
            return self.repository.get_participant(participant_id)

    def create_member(self, *, name: str, email: str, username: str, role: str) -> int:
        values = self.normalize(name, email, username)
        self.validate_role(role)
        with self._operation():
            participant_id = self.repository.create(*values)
            self.repository.add_membership(participant_id, self.context.project_id, role)
            return participant_id

    def update_participant(self, participant_id: int, *, name: str, email: str, username: str) -> None:
        values = self.normalize(name, email, username)
        with self._operation():
            self.repository.update(participant_id, *values)

    def add_member(self, participant_id: int, role: str) -> None:
        self.validate_role(role)
        with self._operation():
            self.repository.add_membership(participant_id, self.context.project_id, role)

    def update_role(self, participant_id: int, role: str) -> None:
        self.validate_role(role)
        with self._operation():
            self.repository.update_role(participant_id, self.context.project_id, role)

    def remove_member(self, participant_id: int) -> None:
        with self._operation():
            if self.repository.is_current_user(participant_id):
                raise ValueError("Você não pode remover seu próprio vínculo e perder o acesso ao projeto.")
            self.repository.remove_membership(participant_id, self.context.project_id)

    def delete_participant(self, participant_id: int) -> None:
        with self._operation():
            if self.repository.is_current_user(participant_id):
                raise ValueError("O cadastro da identidade em uso não pode ser excluído.")
            self.repository.delete(participant_id)
