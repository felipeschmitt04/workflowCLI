"""Smoke-check an installed wheel outside the checkout, using a disposable DB.

Run with the isolated environment's Python, not the editable project environment.
--env-file supplies PostgreSQL settings without copying credentials to the report.
The already cached embedding model is used offline; it is not downloaded here.
"""
import argparse
import asyncio
from datetime import datetime, timezone
from importlib.metadata import version
from importlib.resources import files
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

from dotenv import load_dotenv
import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from textual.widgets import Button, DataTable, Input, Select, TabbedContent, TextArea

import workflowcli
from workflowcli.config import DatabaseConfig
from workflowcli.context import find_context, marker_path
from workflowcli.embeddings import LocalEmbeddings
from workflowcli.repositories.admin_repository import ddl_source
from workflowcli.reports_ui import ReportChart
from workflowcli.services.admin_service import AdminService
from workflowcli.services.embedding_service import EmbeddingService
from workflowcli.services.report_service import ReportService, previous_month
from workflowcli.services.task_service import TaskService
from workflowcli.tui import TaskApp


async def check_ui(connection, context):
    app = TaskApp(connection, context, "Verificação do pacote")
    async with app.run_test(size=(120, 40)) as pilot:
        assert app.query_one("#tasks", DataTable).row_count == 30
        tabs = app.query_one("#main-tabs", TabbedContent)
        for tab in ("projects", "team", "catalog", "reports", "settings"):
            tabs.active = f"{tab}-tab"
            await pilot.pause()
        tabs.active = "reports-tab"
        for key in ("completed", "distribution", "workload"):
            app.query_one("#report-kind", Select).value = key
            await pilot.pause()
            result = app.report_service.run(key, *previous_month()) if key == "completed" else app.report_service.run(key)
            assert app.query_one("#report-table", DataTable).row_count == len(result.rows)
            assert app.query_one(ReportChart).rows == result.rows
        tabs.active = "tasks-tab"
        await pilot.pause()
        app.query_one("#new-task", Button).press()
        await pilot.pause()
        app.screen.query_one("#title", Input).value = "Criada na TUI instalada"
        app.screen.query_one("#description", TextArea).load_text("Texto com 'aspas' e acentuação.")
        app.screen.query_one("#due-date", Input).value = "31/12/2026"
        app.screen.query_one("#editor-save", Button).press()
        await pilot.pause()
        created = next(task for task in app.service.list_tasks() if task.title == "Criada na TUI instalada")
        table = app.query_one("#tasks", DataTable)
        table.move_cursor(row=next(i for i, task in enumerate(app.visible_tasks) if task.id == created.id))
        table.focus()
        await pilot.press("enter")
        app.screen.query_one("#title", Input).value = "Editada na TUI instalada"
        app.screen.query_one("#editor-save", Button).press()
        await pilot.pause()
        assert next(t for t in app.service.list_tasks() if t.id == created.id).title == "Editada na TUI instalada"
        table.move_cursor(row=next(i for i, task in enumerate(app.visible_tasks) if task.id == created.id))
        table.focus()
        await pilot.press("d")
        app.screen.query_one("#confirm", Button).press()
        await pilot.pause()
        assert len(app.service.list_tasks()) == 30
        for size in ((80, 24), (60, 20)):
            await pilot.resize_terminal(*size)
            for tab in ("tasks", "projects", "team", "catalog", "reports", "settings"):
                tabs.active = f"{tab}-tab"
                await pilot.pause()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    package = Path(workflowcli.__file__).resolve()
    assert package.is_relative_to(Path(sys.prefix)), "Use o Python do ambiente onde o wheel foi instalado."
    if args.env_file:
        load_dotenv(args.env_file, interpolate=False)
    assert "criar_schema_projeto" in ddl_source()
    for key in ("completed", "distribution", "workload"):
        assert files("workflowcli").joinpath("queries", f"{key}.sql").is_file()
    assert json.loads(files("workflowcli").joinpath("data", "demo.json").read_text())
    options = conninfo_to_dict(DatabaseConfig.from_environment().dsn)
    database = "workflowcli_install_check_" + uuid4().hex
    checks = []
    with psycopg.connect(**options, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
        try:
            with TemporaryDirectory(prefix="workflowcli_installed_") as directory:
                root = Path(directory)
                environment = os.environ | {
                    "DATABASE_URL": make_conninfo(**(options | {"dbname": database})),
                    "XDG_CONFIG_HOME": str(root / "preferences"),
                    "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1",
                }

                def cli(*arguments):
                    result = subprocess.run(
                        [str(Path(sys.prefix) / "bin" / "workflowcli"), *arguments],
                        cwd=root, env=environment, capture_output=True, text=True, timeout=120,
                    )
                    if result.returncode:
                        raise RuntimeError(f"Comando {arguments[0]} falhou: {result.stderr}")
                    checks.append(" ".join(arguments[:1]))

                cli("--help")
                cli("db-check")
                cli("init", "Pacote instalado", "pacote_instalado", "--root", str(root),
                    "--participant-name", "Verificação", "--participant-email", "pacote@example.invalid",
                    "--participant-username", "pacote", "--description", "Criado fora do checkout.")
                context = find_context(root)[1]
                marker_path(root).unlink()
                cli("recover", "--root", str(root))
                assert find_context(root)[1] == context
                cli("db-seed")
                cli("projects")
                with psycopg.connect(**(options | {"dbname": database}), autocommit=True) as connection:
                    reports = ReportService(connection, context)
                    totals = {"completed": reports.run("completed", *previous_month()).total,
                              "distribution": reports.run("distribution").total,
                              "workload": reports.run("workload").total}
                    assert totals == {"completed": 9, "distribution": 30, "workload": 18}
                    asyncio.run(check_ui(connection, context))
                    tasks = TaskService(connection, context).list_tasks()
                    embeddings = EmbeddingService(connection, context, LocalEmbeddings(allow_download=False))
                    result = embeddings.search(tasks[0].id)
                    assert result.indexed == 30 and result.pending == 0 and len(result.tasks) == 10
                    assert embeddings.search(tasks[0].id).indexed == 0
                cli("embeddings-prepare", "--offline")
                cli("db-drop", "--confirm", f"EXCLUIR {database}")
                with psycopg.connect(**(options | {"dbname": database}), autocommit=True) as connection:
                    assert AdminService(connection).state().tables == []
        finally:
            admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(database)))
    summary = {
        "checked_at": datetime.now(timezone.utc).isoformat(), "python": platform.python_version(),
        "package": version("workflowcli"),
        "dependencies": {name: version(name) for name in ("textual", "fastembed", "psycopg", "pgvector")},
        "isolated_install": True, "resources_present": True, "cli_checks": checks,
        "ui": {"sizes": [[120, 40], [80, 24], [60, 20]], "task_crud": True, "all_tabs": True,
               "report_table_matches_chart": True},
        "report_totals": totals,
        "real_embeddings": {"generated": result.indexed, "neighbors": len(result.tasks), "cache_reused": True},
        "disposable_database_removed": True, "application_database_modified": False,
    }
    args.output.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
