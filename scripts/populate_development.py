"""Populate the current project with a fictional history of workflowCLI itself."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

import psycopg
from psycopg import sql

from workflowcli.config import DatabaseConfig
from workflowcli.context import find_context
from workflowcli.embeddings import LocalEmbeddings
from workflowcli.services.development_data_service import DevelopmentDataService
from workflowcli.services.embedding_service import EmbeddingService
from workflowcli.services.report_service import ReportService, previous_month
from workflowcli.services.task_service import TaskService


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replace-legacy", action="store_true", help="Replace only the old explicitly tagged demo tasks.")
    parser.add_argument("--embeddings", action="store_true", help="Index tasks with the already cached model, offline.")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    marker = find_context(Path.cwd())
    if marker is None:
        parser.error("Execute na pasta de um projeto inicializado.")
    context = marker[1]
    with psycopg.connect(DatabaseConfig.from_environment().dsn, connect_timeout=5, autocommit=True) as connection:
        result = DevelopmentDataService(connection, context).populate(replace_legacy=args.replace_legacy)
        print(f"Carga salva: {result['tasks_added']} tarefas novas; {result['legacy_tasks_replaced']} antigas substituídas.", flush=True)
        if args.embeddings:
            tasks = TaskService(connection, context).list_tasks()
            if tasks:
                search = EmbeddingService(connection, context, LocalEmbeddings(allow_download=False)).search(tasks[0].id)
                result["embeddings_generated"] = search.indexed
                result["embeddings_pending"] = search.pending
        result.update({"generated_at": datetime.now(timezone.utc).isoformat(), "fictional_data": True,
                       "project_id": context.project_id, "schema": context.schema})
        result["tables"] = {table: connection.execute(sql.SQL("SELECT count(*) FROM {}").format(
            sql.Identifier(context.schema, table))).fetchone()[0] for table in (
            "contexto_projeto", "status", "prioridade", "categoria", "checkpoint", "label", "tarefa",
            "comentario", "tarefa_label", "dependencia_tarefa", "embedding_tarefa")}
        result["project_members"] = connection.execute("SELECT count(*) FROM public.participante_projeto WHERE id_projeto=%s",
                                                      (context.project_id,)).fetchone()[0]
        reports = ReportService(connection, context)
        result["reports"] = {key: reports.run(key, *previous_month()).total if key == "completed" else reports.run(key).total
                             for key in ("completed", "distribution", "workload")}
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
