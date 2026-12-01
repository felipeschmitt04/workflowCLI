from dataclasses import dataclass
from datetime import date, datetime


@dataclass(frozen=True)
class ReportSpec:
    key: str
    title: str
    description: str
    columns: tuple[str, ...]
    uses_period: bool = False


REPORTS = {
    "completed": ReportSpec("completed", "Conclusões por responsável",
        "Tarefas atualmente concluídas, agrupadas pelo responsável atual e pela data de conclusão no período escolhido.",
        ("Responsável", "Concluídas"), True),
    "distribution": ReportSpec("distribution", "Distribuição por status e prioridade",
        "Todas as tarefas do projeto, agrupadas pela combinação de status e prioridade. Sem filtro de datas.",
        ("Status", "Prioridade", "Tarefas")),
    "workload": ReportSpec("workload", "Tarefas em aberto por responsável e prioridade",
        "Somente tarefas pendentes ou em andamento, agrupadas pelo responsável atual e pela prioridade. Sem filtro de datas.",
        ("Responsável", "Prioridade", "Tarefas em aberto")),
}


def report_spec(key: str) -> ReportSpec:
    try:
        return REPORTS[key]
    except KeyError as exc:
        raise ValueError("Escolha um dos três relatórios disponíveis.") from exc


@dataclass(frozen=True)
class ReportRow:
    dimensions: tuple[str, ...]
    count: int


@dataclass(frozen=True)
class ReportResult:
    spec: ReportSpec
    rows: list[ReportRow]
    generated_at: datetime
    start: date | None = None
    end: date | None = None

    @property
    def total(self) -> int:
        return sum(row.count for row in self.rows)
