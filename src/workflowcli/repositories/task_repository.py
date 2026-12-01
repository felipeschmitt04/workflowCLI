from __future__ import annotations

from collections.abc import Sequence
from datetime import date

import psycopg
from psycopg import sql

from ..models.task import Task, TaskLabel


class TaskRepository:
    _TASK_SELECT = """
        SELECT
            t.id_tarefa,
            t.titulo,
            t.descricao,
            t.criada_em,
            t.prazo,
            t.concluida_em,
            t.id_status,
            s.nome,
            t.id_prioridade,
            p.nome,
            t.id_categoria,
            t.id_checkpoint,
            t.id_responsavel,
            participante.nome,
            t.id_projeto,
            s.etapa,
            c.nome,
            cp.nome,
            COALESCE((
                SELECT jsonb_agg(jsonb_build_array(l.id_label, l.nome, l.cor)
                                 ORDER BY l.nome, l.id_label)
                FROM tarefa_label AS tl
                JOIN label AS l ON l.id_label = tl.id_label
                WHERE tl.id_tarefa = t.id_tarefa
            ), '[]'::jsonb),
            COALESCE(participante.usuario_banco = session_user, FALSE)
        FROM tarefa AS t
        JOIN status AS s ON s.id_status = t.id_status
        JOIN prioridade AS p ON p.id_prioridade = t.id_prioridade
        LEFT JOIN categoria AS c ON c.id_categoria = t.id_categoria
        LEFT JOIN checkpoint AS cp ON cp.id_checkpoint = t.id_checkpoint
        LEFT JOIN public.participante AS participante
            ON participante.id_participante = t.id_responsavel
    """

    def __init__(self, connection: psycopg.Connection, schema: str) -> None:
        self.connection = connection
        self.schema = schema

    def _set_search_path(self, cursor: psycopg.Cursor) -> None:
        cursor.execute(
            sql.SQL("SET LOCAL search_path TO {}, pg_catalog").format(
                sql.Identifier(self.schema)
            )
        )

    def task_choices(self) -> tuple[list[tuple[str, int]], list[tuple[str, int]]]:
        with self.connection.cursor() as cursor:
            self._set_search_path(cursor)
            cursor.execute("SELECT nome, id_status FROM status ORDER BY id_status")
            statuses = cursor.fetchall()
            cursor.execute("SELECT nome, id_prioridade FROM prioridade ORDER BY nivel")
            priorities = cursor.fetchall()
        return statuses, priorities

    def list_tasks(self, project_id: int) -> list[Task]:
        with self.connection.cursor() as cursor:
            self._set_search_path(cursor)
            cursor.execute(
                self._TASK_SELECT + """
                WHERE t.id_projeto = %s
                ORDER BY t.criada_em DESC, t.id_tarefa DESC
                """,
                (project_id,),
            )
            rows = cursor.fetchall()

        return [self._row_to_task(row) for row in rows]

    def create_task(
        self,
        *,
        project_id: int,
        title: str,
        description: str | None,
        due_date: date | None,
        status_id: int,
        priority_id: int,
        category_id: int | None = None,
        checkpoint_id: int | None = None,
        responsible_id: int | None = None,
    ) -> Task:
        with self.connection.cursor() as cursor:
            self._set_search_path(cursor)
            cursor.execute(
                """
                INSERT INTO tarefa (
                    titulo,
                    descricao,
                    prazo,
                    id_status,
                    id_prioridade,
                    id_categoria,
                    id_checkpoint,
                    id_responsavel,
                    id_projeto
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id_tarefa
                """,
                (
                    title,
                    description,
                    due_date,
                    status_id,
                    priority_id,
                    category_id,
                    checkpoint_id,
                    responsible_id,
                    project_id,
                ),

            )
            row = cursor.fetchone()
            if row is None:
                raise RuntimeError("O PostgreSQL não retornou a tarefa criada.")
            task_id = row[0]

        return self.get_task(task_id=task_id, project_id=project_id)

    def get_task(self, *, task_id: int, project_id: int) -> Task:
        with self.connection.cursor() as cursor:
            self._set_search_path(cursor)
            cursor.execute(
                self._TASK_SELECT + """
                WHERE t.id_projeto = %s AND t.id_tarefa = %s
                """,
                (project_id, task_id),
            )
            row = cursor.fetchone()
        if row is None:
            raise LookupError(f"Tarefa {task_id} não encontrada.")
        return self._row_to_task(row)

    def update_task(
        self,
        *,
        task_id: int,
        project_id: int,
        title: str,
        description: str | None,
        due_date: date | None,
        status_id: int,
        priority_id: int,
        category_id: int | None,
        checkpoint_id: int | None,
        responsible_id: int | None,
    ) -> Task:
        with self.connection.cursor() as cursor:
            self._set_search_path(cursor)
            cursor.execute(
                """
                UPDATE tarefa
                SET
                    titulo = %s,
                    descricao = %s,
                    prazo = %s,
                    id_status  = %s,
                    id_prioridade = %s,
                    id_categoria = %s,
                    id_checkpoint = %s,
                    id_responsavel = %s
                WHERE id_tarefa = %s
                    AND id_projeto = %s
                """,
                (
                    title,
                    description,
                    due_date,
                    status_id,
                    priority_id,
                    category_id,
                    checkpoint_id,
                    responsible_id,
                    task_id,
                    project_id,
                ),
            )
            if cursor.rowcount == 0:
                raise LookupError(f"Tarefa {task_id} não encontrada.")

        return self.get_task(task_id=task_id, project_id=project_id)

    def ensure_completion_allowed(
        self, *, task_id: int, project_id: int, status_id: int
    ) -> None:
        with self.connection.cursor() as cursor:
            self._set_search_path(cursor)
            cursor.execute(
                """
                SELECT EXISTS (
                    SELECT 1
                    FROM status AS destino
                    JOIN dependencia_tarefa AS d
                      ON d.id_tarefa_bloqueada = %s
                    JOIN tarefa AS bloqueadora
                      ON bloqueadora.id_tarefa = d.id_tarefa_bloqueadora
                     AND bloqueadora.id_projeto = %s
                    JOIN status AS atual
                      ON atual.id_status = bloqueadora.id_status
                    WHERE destino.id_status = %s
                      AND destino.etapa = 'done'
                      AND atual.etapa <> 'done'
                )
                """,
                (task_id, project_id, status_id),
            )
            row = cursor.fetchone()
        if row is not None and row[0]:
            raise ValueError(
                "A tarefa não pode ser concluída enquanto houver dependências bloqueadoras não concluídas."
            )

    def update_status(self, *, task_id: int, project_id: int, status_id: int) -> Task:
        with self.connection.cursor() as cursor:
            self._set_search_path(cursor)
            cursor.execute(
                """
                UPDATE tarefa
                SET id_status = %s
                WHERE id_tarefa = %s AND id_projeto = %s
                """,
                (status_id, task_id, project_id),
            )
            if cursor.rowcount == 0:
                raise LookupError(f"Tarefa {task_id} não encontrada.")
        return self.get_task(task_id=task_id, project_id=project_id)

    def delete_task(self, *, task_id: int, project_id: int) -> None:
        with self.connection.cursor() as cursor:
            self._set_search_path(cursor)
            cursor.execute(
                """
                DELETE FROM tarefa
                WHERE id_tarefa = %s
                    AND id_projeto = %s
                """,
                (task_id, project_id),
            )
            if cursor.rowcount == 0:
                raise LookupError(f"Tarefa {task_id} não encontrada.")

    @staticmethod
    def _row_to_task(row: Sequence[object]) -> Task:
        return Task(
            id=row[0],
            title=row[1],
            description=row[2],
            created_at=row[3],
            due_date=row[4],
            completed_at=row[5],
            status_id=row[6],
            status_name=row[7],
            priority_id=row[8],
            priority_name=row[9],
            category_id=row[10],
            checkpoint_id=row[11],
            responsible_id=row[12],
            responsible_name=row[13],
            project_id=row[14],
            status_stage=row[15],
            category_name=row[16],
            checkpoint_name=row[17],
            labels=tuple(TaskLabel(*values) for values in row[18]),
            assigned_to_current_user=row[19],
        )
