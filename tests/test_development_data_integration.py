"""Real DB checks for the optional, larger fictional project history."""
from datetime import date
import os
import unittest
from uuid import uuid4

import psycopg
from psycopg import sql

from workflowcli.context import ProjectContext
from workflowcli.repositories.admin_repository import AdminRepository
from workflowcli.services.demo_service import DemoService
from workflowcli.services.development_data_service import DevelopmentDataService
from workflowcli.services.participant_service import ParticipantService
from workflowcli.services.report_service import ReportService
from workflowcli.services.task_details_service import TaskDetailsService
from workflowcli.services.task_service import TaskService


@unittest.skipUnless(os.getenv("TEST_DATABASE_URL"), "Requer TEST_DATABASE_URL para banco descartável.")
class DevelopmentDataIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.connection = psycopg.connect(os.environ["TEST_DATABASE_URL"], autocommit=True)
        self.addCleanup(self.connection.close)
        with self.connection.transaction():
            AdminRepository(self.connection).setup()
            self.original_people = {row[0] for row in self.connection.execute("SELECT id_participante FROM public.participante")}
            self.addCleanup(self.clean_fixtures)
            token = uuid4().hex
            self.connection.execute("""INSERT INTO public.participante (nome, email, nome_usuario, usuario_banco)
                VALUES ('Operador', %s, %s, session_user) ON CONFLICT (usuario_banco) DO NOTHING""",
                (f"{token}@example.invalid", token))
            schema = "development_" + token
            project_id = self.connection.execute("""INSERT INTO public.projeto (nome,nome_schema,caminho_raiz)
                VALUES ('Histórico',%s,%s) RETURNING id_projeto""", (schema, f"/check/{schema}")).fetchone()[0]
            self.context = ProjectContext(project_id, schema)
            self.connection.execute("""INSERT INTO public.participante_projeto (id_participante,id_projeto)
                SELECT id_participante,%s FROM public.participante WHERE usuario_banco=session_user""", (project_id,))
            self.connection.execute("SELECT public.criar_schema_projeto(%s,%s)", (schema, project_id))
        self.service = DevelopmentDataService(self.connection, self.context)
        self.tasks = TaskService(self.connection, self.context)
        self.people = ParticipantService(self.connection, self.context)

    def clean_fixtures(self):
        with self.connection.transaction():
            if hasattr(self, "context"):
                self.connection.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(self.context.schema)))
                self.connection.execute("DELETE FROM public.participante_projeto WHERE id_projeto=%s", (self.context.project_id,))
                self.connection.execute("DELETE FROM public.projeto WHERE id_projeto=%s", (self.context.project_id,))
            self.connection.execute("DELETE FROM public.participante WHERE NOT (id_participante=ANY(%s))",
                                    (list(self.original_people),))

    def legacy(self):
        with self.connection.transaction():
            DemoService(self.connection).populate(self.context)

    def count(self, table):
        return self.connection.execute(sql.SQL("SELECT count(*) FROM {}").format(
            sql.Identifier(self.context.schema, table))).fetchone()[0]

    def test_replaces_only_legacy_preserves_manual_and_is_repeatable(self):
        self.legacy()
        manual = self.tasks.create_task(title="Minha tarefa", description="Texto próprio", status_id=1, priority_id=1)
        operator = self.connection.execute("SELECT * FROM public.participante WHERE usuario_banco=session_user").fetchone()
        result = self.service.populate(replace_legacy=True, today=date(2026, 11, 21))
        self.assertEqual(result, {"legacy_tasks_replaced": 30, "tasks_added": 120, "tasks_reused": 0, "fixture_tasks": 120})
        after = self.tasks.list_tasks()
        self.assertEqual(len(after), 121)
        self.assertEqual(next(t for t in after if t.id == manual.id), manual)
        self.assertEqual(self.connection.execute("SELECT * FROM public.participante WHERE usuario_banco=session_user").fetchone(), operator)
        self.assertFalse(any("[Demo]" in task.title or "workflowcli:demo" in task.description for task in after))
        self.assertEqual({table: self.count(table) for table in ("comentario", "tarefa_label", "dependencia_tarefa")},
                         {"comentario": 312, "tarefa_label": 240, "dependencia_tarefa": 119})
        self.assertEqual(self.count("categoria"), 12)
        self.assertEqual(self.count("checkpoint"), 12)
        self.assertEqual(self.count("label"), 15)
        self.assertEqual(len(self.people.list_project_members()), 9)
        self.assertEqual(sum(t.status_stage == "done" for t in after), 72)
        self.assertTrue(all(t.completed_at is None or t.created_at <= t.completed_at for t in after))
        invalid_blockers = self.connection.execute(sql.SQL("""SELECT count(*) FROM {edges} e
            JOIN {tasks} a ON a.id_tarefa=e.id_tarefa_bloqueadora
            JOIN {tasks} b ON b.id_tarefa=e.id_tarefa_bloqueada
            JOIN {statuses} sa ON sa.id_status=a.id_status JOIN {statuses} sb ON sb.id_status=b.id_status
            WHERE sb.etapa IN ('done','progress') AND sa.etapa <> 'done'""").format(
                edges=sql.Identifier(self.context.schema, "dependencia_tarefa"),
                tasks=sql.Identifier(self.context.schema, "tarefa"),
                statuses=sql.Identifier(self.context.schema, "status"))).fetchone()[0]
        self.assertEqual(invalid_blockers, 0)
        reports = ReportService(self.connection, self.context)
        self.assertEqual(reports.run("completed", date(2026, 10, 1), date(2026, 10, 31)).total, 36)
        self.assertEqual(reports.run("distribution").total, 121)
        self.assertEqual(reports.run("workload").total, 49)
        self.assertEqual(self.service.populate(replace_legacy=True)["tasks_added"], 0)
        self.assertEqual(self.tasks.list_tasks(), after)
        self.assertEqual(self.count("comentario"), 312)

    def test_refuses_to_remove_legacy_with_manual_comments(self):
        self.legacy()
        before = self.tasks.list_tasks()
        TaskDetailsService(self.connection, self.context).save_comment(before[0].id, "Comentário que eu escrevi")
        members = self.people.list_catalog()
        with self.assertRaisesRegex(ValueError, "comentários próprios"):
            self.service.populate(replace_legacy=True)
        self.assertEqual(self.tasks.list_tasks(), before)
        self.assertEqual(self.people.list_catalog(), members)
        self.assertEqual(self.count("comentario"), 3)

    def test_title_conflict_rolls_back_legacy_removal_and_new_participants(self):
        self.legacy()
        self.tasks.create_task(title="Definir o recorte local do workflowCLI", description="Minha descrição", status_id=1, priority_id=1)
        before = self.tasks.list_tasks()
        members = self.people.list_catalog()
        with self.assertRaisesRegex(ValueError, "conteúdo diferente"):
            self.service.populate(replace_legacy=True)
        self.assertEqual(self.tasks.list_tasks(), before)
        self.assertEqual(self.people.list_catalog(), members)
        self.assertEqual(self.count("comentario"), 2)
        self.assertEqual(self.count("categoria"), 3)
