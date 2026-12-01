import psycopg
from psycopg import sql

from ..models.catalog import CatalogSpec


class CatalogRepository:
    def __init__(self, connection: psycopg.Connection, schema: str) -> None:
        self.connection = connection
        self.schema = schema

    @staticmethod
    def columns(spec: CatalogSpec) -> tuple[str, ...]:
        return (spec.primary_key, *(field.name for field in spec.fields))

    def list_records(self, spec: CatalogSpec) -> list[dict]:
        columns = self.columns(spec)
        order = "nivel" if spec.key == "prioridade" else "nome"
        with self.connection.cursor() as cursor:
            cursor.execute(sql.SQL("SELECT {} FROM {} ORDER BY {}, {}").format(
                sql.SQL(", ").join(map(sql.Identifier, columns)),
                sql.Identifier(self.schema, spec.key), sql.Identifier(order), sql.Identifier(spec.primary_key),
            ))
            return [dict(zip(columns, row)) for row in cursor.fetchall()]

    def save(self, spec: CatalogSpec, values: dict, record_id: int | None = None) -> dict:
        columns = tuple(field.name for field in spec.fields)
        table = sql.Identifier(self.schema, spec.key)
        returning = sql.SQL(", ").join(map(sql.Identifier, self.columns(spec)))
        parameters = [values[name] for name in columns]
        if record_id is None:
            query = sql.SQL("INSERT INTO {} ({}) VALUES ({}) RETURNING {}").format(
                table, sql.SQL(", ").join(map(sql.Identifier, columns)),
                sql.SQL(", ").join(sql.Placeholder() for _ in columns), returning,
            )
        else:
            query = sql.SQL("UPDATE {} SET {} WHERE {} = %s RETURNING {}").format(
                table, sql.SQL(", ").join(sql.SQL("{} = %s").format(sql.Identifier(name)) for name in columns),
                sql.Identifier(spec.primary_key), returning,
            )
            parameters.append(record_id)
        with self.connection.cursor() as cursor:
            cursor.execute(query, parameters)
            row = cursor.fetchone()
            if row is None:
                raise LookupError("Registro não encontrado. Atualize a lista.")
            result = dict(zip(self.columns(spec), row))
            if spec.key == "status" and record_id is not None:
                cursor.execute(sql.SQL("UPDATE {} SET id_status = id_status WHERE id_status = %s").format(
                    sql.Identifier(self.schema, "tarefa")), (record_id,))
        return result

    def delete(self, spec: CatalogSpec, record_id: int) -> None:
        with self.connection.cursor() as cursor:
            cursor.execute(sql.SQL("DELETE FROM {} WHERE {} = %s").format(
                sql.Identifier(self.schema, spec.key), sql.Identifier(spec.primary_key),
            ), (record_id,))
            if cursor.rowcount == 0:
                raise LookupError("Registro não encontrado. Atualize a lista.")
