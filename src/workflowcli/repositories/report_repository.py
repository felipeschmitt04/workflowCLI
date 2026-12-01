from importlib.resources import files

import psycopg
from psycopg import sql

from ..models.report import ReportRow, ReportSpec


class ReportRepository:
    def __init__(self, connection: psycopg.Connection, schema: str) -> None:
        self.connection = connection
        self.schema = schema

    def run(self, spec: ReportSpec, parameters: tuple) -> list[ReportRow]:
        source = files("workflowcli").joinpath("queries", f"{spec.key}.sql").read_text(encoding="utf-8")
        query = sql.SQL(source).format(**{
            table: sql.Identifier(self.schema, table) for table in ("tarefa", "status", "prioridade")
        })
        rows = self.connection.execute(query, parameters).fetchall()
        return [ReportRow(tuple(row[:-1]), int(row[-1])) for row in rows]
