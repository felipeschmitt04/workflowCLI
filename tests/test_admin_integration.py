"""Destructive checks ONLY in a fresh workflowcli_admin_check_* disposable DB."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict

from workflowcli.services.admin_service import AdminService
from workflowcli.services.demo_service import DemoService
from workflowcli.services.task_service import TaskService
from workflowcli.services.report_service import ReportService, previous_month
from workflowcli.cli import open_project
from workflowcli.config import DatabaseConfig
from workflowcli.context import find_context, marker_path
from workflowcli.init_wizard import InitData
from workflowcli.context import ProjectContext
from workflowcli.services.project_service import ProjectService


@unittest.skipUnless(os.getenv("TEST_ADMIN_DATABASE_URL"), "Requer TEST_ADMIN_DATABASE_URL para banco temporário exclusivo.")
class AdminIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dsn = os.environ["TEST_ADMIN_DATABASE_URL"]
        cls.connection = psycopg.connect(cls.dsn, autocommit=True)
        cls.addClassCleanup(cls.connection.close)
        if not cls.connection.info.dbname.startswith("workflowcli_admin_check_"):
            raise RuntimeError("Teste destrutivo recusado: o nome do banco precisa começar com workflowcli_admin_check_.")
        cls.service = AdminService(cls.connection)
        if cls.service.repository.all_tables():
            raise RuntimeError("O banco de teste deve começar sem tabelas.")

    def tearDown(self):
        self.connection.execute("DROP VIEW IF EXISTS public.external_demo_view")
        self.connection.execute("DROP TABLE IF EXISTS public.external_guard")
        self.service.drop_all(self.service.state().confirmation)

    def test_setup_is_repeatable_and_seeding_populates_reports_and_relations(self):
        state = self.service.setup()
        self.assertEqual(len(state.tables), 3)
        self.assertEqual(self.service.setup().tables, state.tables)
        context, added = self.service.seed()
        self.assertEqual(added, 120)
        self.assertEqual(len(self.service.state().tables), 14)
        tasks = TaskService(self.connection, context)
        reports = ReportService(self.connection, context)
        self.assertEqual(reports.run("distribution").total, 120)
        self.assertEqual(reports.run("workload").total, 49)
        self.assertEqual(reports.run("completed", *previous_month()).total, 36)
        before = tasks.list_tasks()
        _, added = self.service.seed(context)
        self.assertEqual(added, 0)
        self.assertEqual(tasks.list_tasks(), before)
        counts = {}
        for table in ("comentario", "tarefa_label", "dependencia_tarefa"):
            counts[table] = self.connection.execute(sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(context.schema, table))).fetchone()[0]
        self.assertEqual(counts, {"comentario": 312, "tarefa_label": 240, "dependencia_tarefa": 119})

    def test_startup_initializes_empty_database_and_recovers_after_global_drop(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            description = "Descrição informada na criação, com 'aspas'.\nSegunda linha."
            data = InitData("Projeto", "projeto", "Pessoa", "startup@example.invalid", "pessoa", "gestor", root, description)
            with patch("workflowcli.cli.DatabaseConfig.from_environment", return_value=DatabaseConfig(self.dsn)), patch("workflowcli.cli.InitWizard") as wizard, patch("workflowcli.cli.TaskApp") as app:
                wizard.return_value.run.return_value = data
                open_project(root)
                original = find_context(root)[1]
                self.assertEqual(ProjectService(self.connection).get(original).description, description)
                self.assertEqual(len(self.service.state().tables), 14)
                self.assertEqual(self.service.state().projects, 1)
                app.assert_called_once()
                self.assertEqual(app.call_args.args[1], original)

                self.service.drop_all(self.service.state().confirmation)
                wizard.return_value.run.return_value = None
                app.reset_mock()
                open_project(root)
                self.assertEqual(self.service.state().tables, [])
                self.assertEqual(find_context(root)[1], original)
                app.assert_not_called()

                replacement = InitData("Reiniciado", "reiniciado", data.participant_name, data.participant_email, data.participant_username, data.role, root)
                wizard.return_value.run.return_value = replacement
                open_project(root)
                current = find_context(root)[1]
                self.assertIsNone(ProjectService(self.connection).get(current).description)
                self.assertEqual(current.schema, "reiniciado")
                self.assertEqual(len(self.service.state().tables), 14)
                self.assertEqual(self.service.state().projects, 1)
                app.assert_called_once()
                self.assertEqual(app.call_args.args[1], current)

                marker_path(root).unlink()
                wizard.reset_mock()
                app.reset_mock()
                open_project(root)
                self.assertEqual(find_context(root)[1], current)
                self.assertEqual(self.service.state().projects, 1)
                wizard.assert_not_called()
                app.assert_called_once()

    def test_wrong_confirmation_preserves_data_and_drop_all_can_be_recreated(self):
        context, _ = self.service.seed()
        with self.assertRaises(ValueError):
            self.service.drop_all("EXCLUIR outro_banco")
        self.assertEqual(len(TaskService(self.connection, context).list_tasks()), 120)
        self.assertEqual(self.service.drop_all(self.service.state().confirmation), 14)
        self.assertEqual(self.service.repository.all_tables(), [])
        self.assertIsNotNone(self.connection.execute("SELECT to_regtype('public.vector')").fetchone()[0])
        _, added = self.service.seed()
        self.assertEqual(added, 120)

    def two_projects(self):
        first, _ = self.service.seed()
        project_id = self.connection.execute("""
            INSERT INTO public.projeto (nome, nome_schema, caminho_raiz)
            VALUES ('Segundo projeto', 'segundo_projeto', 'workflowcli://second-check') RETURNING id_projeto
        """).fetchone()[0]
        self.connection.execute("SELECT public.criar_schema_projeto('segundo_projeto', %s)", (project_id,))
        self.connection.execute("""
            INSERT INTO public.participante_projeto (id_participante, id_projeto, papel)
            SELECT id_participante, %s, 'colaborador' FROM public.participante WHERE usuario_banco = session_user
        """, (project_id,))
        second = ProjectContext(project_id, "segundo_projeto")
        TaskService(self.connection, second).create_task(title="Preservar no segundo projeto", status_id=1, priority_id=1)
        return ProjectService(self.connection), first, second

    def test_project_update_persists_without_changing_identity_or_other_project(self):
        projects, first, second = self.two_projects()
        original = projects.get(first)
        other = projects.get(second)
        changed = projects.update(first, name="  Projeto atualizado [teste] ' ; --  ", description="  Descrição revisada  ")
        self.assertEqual(changed.name, "Projeto atualizado [teste] ' ; --")
        self.assertEqual(changed.description, "Descrição revisada")
        self.assertEqual((changed.id, changed.schema, changed.root), (original.id, original.schema, original.root))
        with psycopg.connect(self.dsn, autocommit=True) as observer:
            self.assertEqual(ProjectService(observer).get(first), changed)
        self.assertEqual(projects.get(second), other)
        self.assertEqual(len(projects.list_projects()), 2)
        for invalid in ("", "  ", "x" * 151, "duas\nlinhas"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                projects.update(first, name=invalid, description=None)
        self.assertEqual(projects.get(first), changed)
        self.assertIsNone(projects.update(first, name="Projeto", description="   ").description)

    def test_project_delete_preserves_other_project_and_global_participants(self):
        projects, first, second = self.two_projects()
        other_tasks = TaskService(self.connection, second).list_tasks()
        participants = self.connection.execute("SELECT * FROM public.participante ORDER BY id_participante").fetchall()
        projects.delete(first, projects.get(first).confirmation)
        self.assertIsNone(self.connection.execute("SELECT to_regnamespace(%s)", (first.schema,)).fetchone()[0])
        self.assertEqual([p.context for p in projects.list_projects()], [second])
        self.assertEqual(TaskService(self.connection, second).list_tasks(), other_tasks)
        self.assertEqual(self.connection.execute("SELECT * FROM public.participante ORDER BY id_participante").fetchall(), participants)
        self.assertEqual(self.connection.execute("SELECT count(*) FROM public.participante_projeto WHERE id_projeto = %s", (first.project_id,)).fetchone()[0], 0)
        self.assertEqual(len(self.service.state().tables), 14)

    def test_project_delete_requires_current_exact_confirmation(self):
        projects, first, _ = self.two_projects()
        before = projects.get(first)
        with self.assertRaises(ValueError):
            projects.delete(first, "EXCLUIR outro projeto")
        self.assertEqual(len(TaskService(self.connection, first).list_tasks()), 120)
        current = projects.update(first, name="Nome mudou", description=None)
        with self.assertRaises(ValueError):
            projects.delete(first, before.confirmation)
        self.assertEqual(projects.get(first), current)

    def test_project_access_is_rechecked_for_reads_updates_and_deletes(self):
        projects, first, second = self.two_projects()
        project = projects.get(second)
        self.connection.execute("DELETE FROM public.participante_projeto WHERE id_projeto = %s", (second.project_id,))
        for operation in (lambda: projects.get(second), lambda: projects.update(second, name="Negado", description=None),
                          lambda: projects.delete(second, project.confirmation),
                          lambda: projects.get(ProjectContext(first.project_id, second.schema))):
            with self.assertRaises(PermissionError):
                operation()
        self.assertEqual(self.connection.execute("SELECT nome FROM public.projeto WHERE id_projeto = %s", (second.project_id,)).fetchone()[0], project.name)
        self.assertIsNotNone(self.connection.execute("SELECT to_regnamespace(%s)", (second.schema,)).fetchone()[0])

    def test_project_delete_rolls_back_for_external_view(self):
        projects, first, second = self.two_projects()
        project = projects.get(first)
        self.connection.execute(sql.SQL("CREATE VIEW public.external_demo_view AS SELECT id_tarefa FROM {}").format(sql.Identifier(first.schema, "tarefa")))
        with self.assertRaisesRegex(ValueError, "desfeita integralmente"):
            projects.delete(first, project.confirmation)
        self.assertEqual(projects.get(first), project)
        self.assertEqual(len(TaskService(self.connection, first).list_tasks()), 120)
        self.assertEqual(len(TaskService(self.connection, second).list_tasks()), 1)

    def test_project_delete_rolls_back_already_dropped_schema_if_catalog_fk_blocks(self):
        projects, first, _ = self.two_projects()
        project = projects.get(first)
        self.connection.execute("CREATE TABLE public.external_guard (id integer REFERENCES public.projeto(id_projeto))")
        self.connection.execute("INSERT INTO public.external_guard VALUES (%s)", (first.project_id,))
        with self.assertRaisesRegex(ValueError, "desfeita integralmente"):
            projects.delete(first, project.confirmation)
        self.assertEqual(projects.get(first), project)
        self.assertEqual(len(TaskService(self.connection, first).list_tasks()), 120)
        self.assertEqual(len(self.service.state().tables), 25)

    def test_project_delete_refuses_extra_objects_inside_project_schema(self):
        projects, first, _ = self.two_projects()
        self.connection.execute(sql.SQL("CREATE TABLE {} (id integer)").format(sql.Identifier(first.schema, "external_guard")))
        try:
            with self.assertRaisesRegex(ValueError, "desfeita integralmente"):
                projects.delete(first, projects.get(first).confirmation)
            self.assertEqual(len(TaskService(self.connection, first).list_tasks()), 120)
        finally:
            self.connection.execute(sql.SQL("DROP TABLE {} RESTRICT").format(sql.Identifier(first.schema, "external_guard")))

    def test_foreign_table_blocks_drop_without_touching_application_tables(self):
        context, _ = self.service.seed()
        self.connection.execute("CREATE TABLE public.external_guard (id integer)")
        with self.assertRaisesRegex(ValueError, "externas"):
            self.service.drop_all(self.service.state().confirmation)
        self.assertEqual(len(TaskService(self.connection, context).list_tasks()), 120)
        self.assertIsNotNone(self.connection.execute("SELECT to_regclass('public.external_guard')").fetchone()[0])

    def test_external_view_dependency_rolls_back_all_ddl(self):
        context, _ = self.service.seed()
        self.connection.execute(sql.SQL("CREATE VIEW public.external_demo_view AS SELECT id_tarefa FROM {}").format(sql.Identifier(context.schema, "tarefa")))
        with self.assertRaisesRegex(ValueError, "desfeita integralmente"):
            self.service.drop_all(self.service.state().confirmation)
        self.assertEqual(len(TaskService(self.connection, context).list_tasks()), 120)
        self.assertEqual(len(self.service.state().tables), 14)

    def test_seed_conflict_rolls_back_partial_inserts(self):
        self.service.setup()
        with self.service.operation():
            context = DemoService(self.connection).demo_project()
        tasks = TaskService(self.connection, context)
        task = tasks.create_task(title="Definir o recorte local do workflowCLI", description="Registro pré-existente", status_id=1, priority_id=1)
        with self.assertRaisesRegex(ValueError, "Título já cadastrado"):
            self.service.seed(context)
        self.assertEqual(tasks.list_tasks(), [task])
        self.assertEqual(self.connection.execute("SELECT count(*) FROM public.participante").fetchone()[0], 1)
        self.assertEqual(self.connection.execute("SELECT count(*) FROM workflowcli_demo.categoria").fetchone()[0], 0)

    def test_non_owner_cannot_prepare_seed_or_drop(self):
        if not self.connection.execute("SELECT rolsuper FROM pg_roles WHERE rolname = session_user").fetchone()[0]:
            self.skipTest("O teste de outro login requer superusuário para criar papel temporário.")
        role = f"workflowcli_admin_role_{uuid4().hex[:12]}"
        self.connection.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(sql.Identifier(role), sql.Literal("temporary-admin-check")))
        try:
            options = conninfo_to_dict(self.dsn)
            options.update(user=role, password="temporary-admin-check")
            with psycopg.connect(**options, autocommit=True) as other:
                service = AdminService(other)
                self.assertFalse(service.state().can_manage)
                for operation in (service.setup, service.seed, lambda: service.drop_all(f"EXCLUIR {other.info.dbname}")):
                    with self.assertRaises(PermissionError):
                        operation()
        finally:
            self.connection.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))
