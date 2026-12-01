"""Generate deterministic TUI screenshots used by the final report."""

import asyncio
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

from textual.widgets import Select, TabbedContent

from workflowcli.context import ProjectContext
from workflowcli.models.project import Project
from workflowcli.models.report import ReportResult, ReportRow, report_spec
from workflowcli.models.task import Task, TaskLabel
from workflowcli.tui import TaskApp


OUTPUT = Path(__file__).resolve().parents[1] / "docs" / "report-examples"
NOW = datetime(2026, 11, 19, 22, 34, tzinfo=timezone.utc)


def task(identifier, title, status, stage, priority, responsible, due, labels=()):
    return Task(identifier, title, "Atividade demonstrativa do projeto de banco de dados.", NOW, due, None,
                {"pending": 1, "progress": 2, "done": 3}[stage], status,
                {"baixa": 1, "média": 2, "alta": 3}[priority], priority, 1, 1,
                identifier if responsible else None, responsible, 1, stage, "Banco de dados", "Entrega final",
                tuple(labels), responsible == "Ana")


TASKS = [
    task(1, "Revisar modelo conceitual", "Pendente", "pending", "alta", "Ana", date(2026, 11, 20),
         (TaskLabel(1, "Modelagem", "#89B4FA"),)),
    task(2, "Validar script DDL", "Em andamento", "progress", "média", "Bruno", date(2026, 11, 21),
         (TaskLabel(2, "PostgreSQL", "#A6E3A1"),)),
    task(3, "Conferir consultas agregadas", "Em andamento", "progress", "alta", "Ana", date(2026, 11, 21),
         (TaskLabel(3, "Relatórios", "#F9E2AF"),)),
    task(4, "Preparar apresentação", "Pendente", "pending", "média", None, date(2026, 11, 23)),
    task(5, "Implementar busca semântica", "Concluída", "done", "alta", "Bruno", date(2026, 11, 18),
         (TaskLabel(4, "IA", "#CBA6F7"),)),
    task(6, "Testar operações de cadastro", "Concluída", "done", "baixa", "Ana", date(2026, 11, 18)),
]


def report_result(key, start=None, end=None):
    rows = {
        "completed": [ReportRow(("Ana (#2)",), 1), ReportRow(("Bruno (#3)",), 1)],
        "distribution": [ReportRow(("Pendente", "Baixa"), 2), ReportRow(("Concluída", "Alta"), 1)],
        "workload": [ReportRow(("Ana (#2)", "Baixa"), 2), ReportRow(("Bruno (#3)", "Média"), 1),
                     ReportRow(("Sem responsável", "Alta"), 1)],
    }[key]
    return ReportResult(report_spec(key), rows, NOW, start, end)


async def generate() -> None:
    task_service = MagicMock()
    task_service.list_tasks.return_value = TASKS

    participant_service = MagicMock()
    participant_service.list_project_members.return_value = [
        (2, "Ana Martins", "ana@example.com", "gestor"),
        (3, "Bruno Lima", "bruno@example.com", "desenvolvedor"),
        (4, "Carla Souza", "carla@example.com", "colaborador"),
    ]

    catalog_service = MagicMock()
    catalog_service.list_records.return_value = [
        {"id_categoria": 1, "nome": "Banco de dados", "descricao": "Modelagem, DDL e consultas"},
        {"id_categoria": 2, "nome": "Interface", "descricao": "Telas e experiência de uso"},
        {"id_categoria": 3, "nome": "Qualidade", "descricao": "Testes e validações"},
    ]

    report_service = MagicMock()
    report_service.run.side_effect = report_result

    project_service = MagicMock()
    project_service.list_projects.return_value = [
        Project(1, "Trabalho de Banco de Dados", "trabalho_bd", "/projetos/trabalho-bd",
                "Projeto ativo utilizado na demonstração."),
        Project(2, "Aplicação de Pesquisa", "pesquisa", "/projetos/pesquisa",
                "Projeto adicional acessível ao participante."),
    ]

    app = TaskApp(MagicMock(), ProjectContext(1, "trabalho_bd"), "Trabalho de Banco de Dados")
    app.service = task_service
    app.participant_service = participant_service
    app.catalog_service = catalog_service
    app.report_service = report_service

    OUTPUT.mkdir(parents=True, exist_ok=True)
    with patch("workflowcli.tui.ProjectService", return_value=project_service):
        async with app.run_test(size=(122, 42)) as pilot:
            await pilot.pause()
            screenshots = [("application-tasks.svg", "workflowCLI · Tarefas")]
            tabs = app.query_one("#main-tabs", TabbedContent)
            for tab, filename, title in (
                ("projects-tab", "application-projects.svg", "workflowCLI · Projetos"),
                ("team-tab", "application-team.svg", "workflowCLI · Equipe"),
                ("catalog-tab", "application-catalog.svg", "workflowCLI · Cadastros"),
            ):
                tabs.active = tab
                await pilot.pause()
                screenshots.append((filename, title))
                (OUTPUT / filename).write_text(app.export_screenshot(title=title), encoding="utf-8")

            tabs.active = "reports-tab"
            await pilot.pause()
            app.query_one("#report-kind", Select).value = "workload"
            await pilot.pause()
            (OUTPUT / "workload.svg").write_text(
                app.export_screenshot(title="workflowCLI · tarefas em aberto"), encoding="utf-8"
            )

            tabs.active = "tasks-tab"
            await pilot.pause()
            (OUTPUT / screenshots[0][0]).write_text(
                app.export_screenshot(title=screenshots[0][1]), encoding="utf-8"
            )


if __name__ == "__main__":
    asyncio.run(generate())
