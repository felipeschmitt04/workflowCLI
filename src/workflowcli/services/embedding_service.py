"""Local inference outside transactions; short, access-checked database operations."""
from contextlib import contextmanager
from dataclasses import dataclass
from threading import Event
from collections.abc import Iterator

import psycopg

from ..access import validate_access
from ..context import ProjectContext
from ..embeddings import LocalEmbeddings
from ..models.embedding import EmbeddingInfo
from ..repositories.embedding_repository import EmbeddingRepository
from ..repositories.task_repository import TaskRepository


@dataclass(frozen=True)
class SimilarTask:
    id: int
    title: str
    status: str
    score: float


@dataclass(frozen=True)
class SimilarityResult:
    tasks: list[SimilarTask]
    indexed: int
    pending: int


class EmbeddingService:
    def __init__(self, connection: psycopg.Connection, context: ProjectContext,
                 backend: LocalEmbeddings | None = None) -> None:
        self.connection = connection
        self.context = context
        self.backend = backend or LocalEmbeddings()
        self.repository = EmbeddingRepository(connection, context.schema)

    @contextmanager
    def operation(self) -> Iterator[None]:
        try:
            with self.connection.transaction():
                validate_access(self.connection, self.context)
                yield
        except (psycopg.errors.UndefinedColumn, psycopg.errors.UndefinedTable) as exc:
            raise RuntimeError("Atualize o banco com scripts/upgrade.sql antes de usar a busca semântica.") from exc

    def search(self, task_id: int, cancelled: Event | None = None) -> SimilarityResult:
        backend = self.backend
        with self.operation():
            TaskRepository(self.connection, self.context.schema).get_task(
                task_id=task_id, project_id=self.context.project_id)
            pending = self.repository.pending(self.context.project_id, backend.model_key, backend.dimensions)
        indexed = 0
        for start in range(0, len(pending), 16):
            if cancelled and cancelled.is_set():
                return SimilarityResult([], indexed, len(pending) - start)
            batch = pending[start:start + 16]
            vectors = backend.encode([text for _, text in batch])
            if cancelled and cancelled.is_set():
                return SimilarityResult([], indexed, len(pending) - start)
            with self.operation():
                for (identifier, text), vector in zip(batch, vectors, strict=True):
                    indexed += self.repository.store(self.context.project_id, identifier, text, vector, backend.model_key)
        with self.operation():
            TaskRepository(self.connection, self.context.schema).get_task(
                task_id=task_id, project_id=self.context.project_id)
            remaining = self.repository.pending(self.context.project_id, backend.model_key, backend.dimensions)
            if any(identifier == task_id for identifier, _ in remaining):
                raise RuntimeError("O texto desta tarefa mudou durante a geração. Execute a busca novamente.")
            rows = self.repository.similar(self.context.project_id, task_id, backend.model_key, backend.dimensions)
        return SimilarityResult([SimilarTask(*row) for row in rows], indexed, len(remaining))

    def info(self, task_id: int) -> EmbeddingInfo:
        with self.operation():
            return self.repository.info(self.context.project_id, task_id, self.backend.model_key, self.backend.dimensions)

    def generate(self, task_id: int, cancelled: Event | None = None) -> EmbeddingInfo | None:
        with self.operation():
            source = self.repository.task_source(self.context.project_id, task_id)
        if cancelled and cancelled.is_set():
            return None
        vector, = self.backend.encode([source])
        if cancelled and cancelled.is_set():
            return None
        with self.operation():
            if cancelled and cancelled.is_set():
                return None
            if not self.repository.store(self.context.project_id, task_id, source, vector, self.backend.model_key):
                raise RuntimeError("O texto da tarefa mudou durante a geração. Atualize e tente novamente.")
            return self.repository.info(self.context.project_id, task_id, self.backend.model_key, self.backend.dimensions)

    def delete(self, expected: EmbeddingInfo) -> None:
        with self.operation():
            if expected.id is None:
                raise ValueError("Esta tarefa ainda não possui embedding para remover.")
            self.repository.delete(self.context.project_id, expected)


def search_in_background(parameters: dict[str, str], context: ProjectContext, task_id: int,
                         cancelled: Event, backend: LocalEmbeddings) -> SimilarityResult:
    """The TUI connection is never used by the background thread."""
    with psycopg.connect(**parameters, autocommit=True) as connection:
        return EmbeddingService(connection, context, backend).search(task_id, cancelled)


def generate_in_background(parameters: dict[str, str], context: ProjectContext, task_id: int,
                           cancelled: Event, backend: LocalEmbeddings) -> EmbeddingInfo | None:
    with psycopg.connect(**parameters, autocommit=True) as connection:
        return EmbeddingService(connection, context, backend).generate(task_id, cancelled)
