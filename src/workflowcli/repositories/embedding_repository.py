"""Explicit pgvector queries; only current text, model and dimensions may match."""
import psycopg
from psycopg import sql

from ..models.embedding import EmbeddingInfo


class EmbeddingRepository:
    def __init__(self, connection: psycopg.Connection, schema: str) -> None:
        self.connection = connection
        self.tasks = sql.Identifier(schema, "tarefa")
        self.embeddings = sql.Identifier(schema, "embedding_tarefa")
        self.statuses = sql.Identifier(schema, "status")

    @staticmethod
    def source(alias: str = "t") -> sql.Composed:
        return sql.SQL("({}.titulo || E'\\n\\n' || coalesce({}.descricao, ''))").format(
            sql.Identifier(alias), sql.Identifier(alias))

    def pending(self, project_id: int, model: str, dimensions: int) -> list[tuple[int, str]]:
        return self.connection.execute(sql.SQL("""
            SELECT t.id_tarefa, {source} FROM {tasks} AS t
            LEFT JOIN {embeddings} AS e ON e.id_tarefa = t.id_tarefa
            WHERE t.id_projeto = %s AND NOT coalesce(
                e.modelo = %s AND public.vector_dims(e.vetor) = %s
                AND e.texto_origem = {source}, false)
            ORDER BY t.id_tarefa
        """).format(source=self.source(), tasks=self.tasks, embeddings=self.embeddings),
            (project_id, model, dimensions)).fetchall()

    def info(self, project_id: int, task_id: int, model: str, dimensions: int) -> EmbeddingInfo:
        row = self.connection.execute(sql.SQL("""
            SELECT t.id_tarefa, e.id_embedding, e.modelo, public.vector_dims(e.vetor),
                   e.gerado_em, e.texto_origem,
                   coalesce(e.modelo = %s AND public.vector_dims(e.vetor) = %s
                            AND e.texto_origem = {source}, false)
            FROM {tasks} AS t LEFT JOIN {embeddings} AS e USING (id_tarefa)
            WHERE t.id_projeto = %s AND t.id_tarefa = %s
        """).format(tasks=self.tasks, embeddings=self.embeddings, source=self.source()),
            (model, dimensions, project_id, task_id)).fetchone()
        if row is None:
            raise LookupError("Tarefa não encontrada neste projeto.")
        return EmbeddingInfo(*row)

    def task_source(self, project_id: int, task_id: int) -> str:
        row = self.connection.execute(sql.SQL("""
            SELECT {source} FROM {tasks} AS t WHERE t.id_projeto = %s AND t.id_tarefa = %s
        """).format(source=self.source(), tasks=self.tasks), (project_id, task_id)).fetchone()
        if row is None:
            raise LookupError("Tarefa não encontrada neste projeto.")
        return row[0]

    def delete(self, project_id: int, expected: EmbeddingInfo) -> None:
        self.connection.execute(sql.SQL("""
            SELECT id_tarefa FROM {tasks} WHERE id_projeto = %s AND id_tarefa = %s FOR UPDATE
        """).format(tasks=self.tasks), (project_id, expected.task_id))
        cursor = self.connection.execute(sql.SQL("""
            DELETE FROM {embeddings} AS e USING {tasks} AS t
            WHERE e.id_tarefa = t.id_tarefa AND t.id_projeto = %s AND t.id_tarefa = %s
              AND e.id_embedding = %s AND e.gerado_em = %s
        """).format(embeddings=self.embeddings, tasks=self.tasks),
            (project_id, expected.task_id, expected.id, expected.generated_at))
        if cursor.rowcount != 1:
            raise RuntimeError("O embedding mudou ou já foi removido. Atualize os metadados antes de confirmar novamente.")

    def store(self, project_id: int, task_id: int, source: str, vector: list[float], model: str) -> bool:
        row = self.connection.execute(sql.SQL("""
            SELECT {source} FROM {tasks} AS t
            WHERE t.id_tarefa = %s AND t.id_projeto = %s FOR UPDATE
        """).format(source=self.source(), tasks=self.tasks), (task_id, project_id)).fetchone()
        if row is None or row[0] != source:
            return False
        self.connection.execute(sql.SQL("""
            INSERT INTO {embeddings} (id_tarefa, vetor, modelo, texto_origem)
            VALUES (%s, %s::public.vector, %s, %s)
            ON CONFLICT (id_tarefa) DO UPDATE SET vetor = excluded.vetor,
                modelo = excluded.modelo, texto_origem = excluded.texto_origem,
                gerado_em = CURRENT_TIMESTAMP
        """).format(embeddings=self.embeddings), (task_id, str(vector), model, source))
        return True

    def similar(self, project_id: int, task_id: int, model: str, dimensions: int) -> list[tuple]:
        return self.connection.execute(sql.SQL("""
            WITH valid AS MATERIALIZED (
                SELECT t.id_tarefa, t.titulo, t.id_status, e.vetor
                FROM {tasks} AS t JOIN {embeddings} AS e USING (id_tarefa)
                WHERE t.id_projeto = %s AND e.modelo = %s
                  AND public.vector_dims(e.vetor) = %s AND e.texto_origem = {source}
            )
            SELECT other.id_tarefa, other.titulo, s.nome,
                   1 - (other.vetor OPERATOR(public.<=>) base.vetor) AS score
            FROM valid AS base CROSS JOIN valid AS other
            JOIN {statuses} AS s ON s.id_status = other.id_status
            WHERE base.id_tarefa = %s AND other.id_tarefa <> base.id_tarefa
            ORDER BY score DESC, other.id_tarefa LIMIT 10
        """).format(tasks=self.tasks, embeddings=self.embeddings, source=self.source(),
                     statuses=self.statuses),
            (project_id, model, dimensions, task_id)).fetchall()
