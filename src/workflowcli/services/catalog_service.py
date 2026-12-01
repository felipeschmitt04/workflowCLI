from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
import re

import psycopg

from ..access import validate_access
from ..context import ProjectContext
from ..models.catalog import CatalogSpec, STAGES, catalog_spec
from ..repositories.catalog_repository import CatalogRepository


class CatalogService:
    def __init__(self, connection: psycopg.Connection, context: ProjectContext) -> None:
        self.connection = connection
        self.context = context
        self.repository = CatalogRepository(connection, context.schema)

    @contextmanager
    def operation(self) -> Iterator[None]:
        try:
            with self.connection.transaction():
                validate_access(self.connection, self.context)
                yield
        except psycopg.errors.UniqueViolation as exc:
            raise ValueError("Já existe um registro com esse nome ou nível. Escolha outro valor.") from exc
        except psycopg.errors.ForeignKeyViolation as exc:
            raise ValueError("Este registro está em uso. Altere as tarefas que o utilizam antes de excluí-lo.") from exc
        except psycopg.errors.CheckViolation as exc:
            raise ValueError("Os valores não atendem às regras do cadastro. Confira nível, etapa e datas.") from exc
        except psycopg.errors.UndefinedColumn as exc:
            raise RuntimeError("A estrutura do banco está desatualizada. Execute a atualização descrita no README.") from exc

    @staticmethod
    def normalize(spec: CatalogSpec, values: dict) -> dict:
        if set(values) != {field.name for field in spec.fields}:
            raise ValueError("Preencha os campos do cadastro selecionado.")
        result = {}
        for field in spec.fields:
            value = values[field.name]
            value = str(value).strip() if value is not None else ""
            if not value:
                if field.required:
                    raise ValueError(f"Preencha {field.label.lower()}.")
                result[field.name] = None
                continue
            if field.max_length and len(value) > field.max_length:
                raise ValueError(f"{field.label}: limite de {field.max_length} caracteres.")
            if field.kind == "integer":
                if not re.fullmatch(r"[0-9]+", value) or not 0 < int(value) <= 2147483647:
                    raise ValueError("O nível deve ser um inteiro positivo de até 2147483647.")
                value = int(value)
            elif field.kind == "date":
                try:
                    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
                        raise ValueError
                    value = date.fromisoformat(value)
                except ValueError as exc:
                    raise ValueError(f"{field.label}: use uma data válida no formato AAAA-MM-DD.") from exc
            elif field.kind == "stage" and value not in {key for _, key in STAGES}:
                raise ValueError("Escolha uma etapa válida para o status.")
            elif field.kind == "color":
                if not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
                    raise ValueError("A cor deve usar seis dígitos hexadecimais, por exemplo #A7C080.")
                value = value.upper()
            result[field.name] = value
        if spec.key == "checkpoint" and result["data_inicio"] and result["data_fim"] and result["data_fim"] < result["data_inicio"]:
            raise ValueError("A data de fim não pode ser anterior à data de início.")
        return result

    def list_records(self, key: str) -> list[dict]:
        spec = catalog_spec(key)
        with self.operation():
            return self.repository.list_records(spec)

    def save(self, key: str, values: dict, record_id: int | None = None) -> dict:
        spec = catalog_spec(key)
        normalized = self.normalize(spec, values)
        with self.operation():
            return self.repository.save(spec, normalized, record_id)

    def delete(self, key: str, record_id: int) -> None:
        spec = catalog_spec(key)
        with self.operation():
            self.repository.delete(spec, record_id)
