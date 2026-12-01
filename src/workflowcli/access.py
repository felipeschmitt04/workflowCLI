from __future__ import annotations

import psycopg

from .context import ProjectContext


def list_accessible_projects(conn: psycopg.Connection) -> list[tuple[int, str, str]]:
    with conn.cursor() as cursor:
        cursor.execute(
            """
            SELECT p.id_projeto, p.nome, p.nome_schema
            FROM public.projeto AS p
            JOIN public.participante_projeto AS pp USING (id_projeto)
            JOIN public.participante AS u USING (id_participante)
            JOIN pg_catalog.pg_namespace AS n ON n.nspname = p.nome_schema
            WHERE p.ativo AND u.usuario_banco = session_user
            ORDER BY p.nome ASC
            """,
        )
        return cursor.fetchall()

def validate_access(conn: psycopg.Connection, context: ProjectContext) -> None:
    with conn.cursor() as cursor:
        cursor.execute(
            """
            SELECT 1
            FROM public.projeto AS p
            JOIN public.participante_projeto AS pp USING (id_projeto)
            JOIN public.participante AS u USING (id_participante)
            JOIN pg_catalog.pg_namespace AS n ON n.nspname = p.nome_schema
            WHERE p.id_projeto = %s AND p.nome_schema = %s AND p.ativo AND u.usuario_banco = session_user
            """,
            (context.project_id, context.schema),
        )
        if cursor.fetchone() is None:
            raise PermissionError(
                "Projeto inválido, inativo ou sem acesso para o usuário do banco."
            )