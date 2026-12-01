from datetime import date, datetime, time, timedelta

import psycopg

from ..access import validate_access
from ..context import ProjectContext
from ..models.report import ReportResult, report_spec
from ..repositories.report_repository import ReportRepository


def previous_month(today: date | None = None) -> tuple[date, date]:
    end = (today or date.today()).replace(day=1) - timedelta(days=1)
    return end.replace(day=1), end


class ReportService:
    def __init__(self, connection: psycopg.Connection, context: ProjectContext) -> None:
        self.connection = connection
        self.context = context
        self.repository = ReportRepository(connection, context.schema)

    def run(self, key: str, start: date | None = None, end: date | None = None) -> ReportResult:
        spec = report_spec(key)
        parameters = (self.context.project_id,)
        if spec.uses_period:
            if not isinstance(start, date) or not isinstance(end, date):
                raise ValueError("Preencha as datas de início e fim do período.")
            if end < start:
                raise ValueError("A data final não pode ser anterior à inicial.")
            try:
                lower = datetime.combine(start, time.min).astimezone()
                upper = datetime.combine(end + timedelta(days=1), time.min).astimezone()
            except (ValueError, OverflowError) as exc:
                raise ValueError("Escolha um período válido com término anterior a 31/12/9999.") from exc
            parameters += (lower, upper)
        else:
            start = end = None
        try:
            with self.connection.transaction():
                validate_access(self.connection, self.context)
                rows = self.repository.run(spec, parameters)
        except (psycopg.errors.UndefinedTable, psycopg.errors.UndefinedColumn) as exc:
            raise RuntimeError("Atualize o banco com scripts/upgrade.sql antes de consultar os relatórios.") from exc
        return ReportResult(spec, rows, datetime.now().astimezone(), start, end)
