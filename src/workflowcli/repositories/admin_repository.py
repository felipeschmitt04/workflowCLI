"""DDL and inventory for the application's registered tables; no DROP CASCADE."""
from pathlib import Path
import sys

import psycopg
from psycopg import sql

from ..context import validate_schema

CATALOG_TABLES = ("participante", "projeto", "participante_projeto")
PROJECT_TABLES = ("contexto_projeto", "status", "prioridade", "categoria", "checkpoint",
                  "label", "tarefa", "embedding_tarefa", "comentario", "tarefa_label", "dependencia_tarefa")


def ddl_source() -> str:
    source = Path(__file__).resolve().parents[3] / "scripts" / "ddl.sql"
    installed = Path(sys.prefix) / "share" / "workflowcli" / "ddl.sql"
    path = source if source.is_file() else installed
    if not path.is_file():
        raise RuntimeError("DDL não encontrado. Reinstale o workflowCLI com uv sync.")
    return path.read_text(encoding="utf-8")


class AdminRepository:
    def __init__(self, connection: psycopg.Connection) -> None:
        self.connection = connection

    def identity(self) -> tuple[str, bool]:
        return self.connection.execute("""
            SELECT d.datname, r.rolsuper OR pg_has_role(session_user, d.datdba, 'USAGE')
            FROM pg_database d JOIN pg_roles r ON r.rolname = session_user
            WHERE d.datname = current_database()
        """).fetchone()

    def lock(self) -> None:
        self.connection.execute("SELECT pg_advisory_xact_lock(7130, (SELECT oid::integer FROM pg_database WHERE datname = current_database()))")

    def catalog_exists(self) -> bool:
        return self.connection.execute("SELECT to_regclass('public.projeto') IS NOT NULL").fetchone()[0]

    def projects(self) -> list[tuple[int, str, str]]:
        if not self.catalog_exists():
            return []
        rows = self.connection.execute("SELECT id_projeto, nome, nome_schema FROM public.projeto ORDER BY id_projeto").fetchall()
        for _, _, schema in rows:
            validate_schema(schema)
        return rows

    def all_tables(self) -> list[tuple[str, str]]:
        return self.connection.execute("""
            SELECT n.nspname, c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE c.relkind IN ('r', 'p', 'f') AND n.nspname <> 'information_schema'
              AND n.nspname !~ '^pg_'
              AND NOT EXISTS (SELECT 1 FROM pg_depend d WHERE d.classid = 'pg_class'::regclass
                              AND d.objid = c.oid AND d.deptype = 'e')
            ORDER BY n.nspname, c.relname
        """).fetchall()

    def known_tables(self) -> list[tuple[str, str]]:
        allowed = {("public", name) for name in CATALOG_TABLES}
        allowed.update((schema, name) for _, _, schema in self.projects() for name in PROJECT_TABLES)
        return [row for row in self.all_tables() if row in allowed]

    def setup(self) -> None:
        self.connection.execute(ddl_source())
        for project_id, _, schema in self.projects():
            self.connection.execute("SELECT public.criar_schema_projeto(%s, %s)", (schema, project_id))
            self.connection.execute(sql.SQL("""
                UPDATE {tasks} t SET id_status = t.id_status FROM {statuses} s
                WHERE s.id_status = t.id_status AND ((s.etapa = 'done' AND t.concluida_em IS NULL)
                  OR (s.etapa <> 'done' AND t.concluida_em IS NOT NULL))
            """).format(tasks=sql.Identifier(schema, "tarefa"), statuses=sql.Identifier(schema, "status")))

    def drop_all(self) -> int:
        if self.catalog_exists():
            self.connection.execute("LOCK TABLE public.projeto IN SHARE ROW EXCLUSIVE MODE")
        projects = self.projects()
        known = self.known_tables()
        unknown = set(self.all_tables()) - set(known)
        if unknown:
            names = ", ".join(f"{schema}.{name}" for schema, name in sorted(unknown))
            raise ValueError(f"Há tabelas externas ao workflowCLI: {names}. Use um banco exclusivo para a limpeza completa.")
        if known:
            identifiers = sql.SQL(", ").join(sql.Identifier(*row) for row in known)
            self.connection.execute(sql.SQL("DROP TABLE {} RESTRICT").format(identifiers))
        for _, _, schema in projects:
            self.connection.execute(sql.SQL("DROP SCHEMA IF EXISTS {} RESTRICT").format(sql.Identifier(schema)))
        for signature in ("criar_schema_projeto(text, integer)", "criar_schema_projeto(text)",
                          "sincronizar_conclusao_tarefa()", "validar_dependencia_tarefa()",
                          "validar_conclusao_tarefa()"):
            self.connection.execute(sql.SQL("DROP FUNCTION IF EXISTS public.{} RESTRICT").format(sql.SQL(signature)))
        return len(known)
