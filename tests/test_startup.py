import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import psycopg

from workflowcli.cli import init_project, open_project
from workflowcli.context import ProjectContext, find_context, marker_path, write_context
from workflowcli.init_wizard import InitData
from workflowcli.models.project import Project
from workflowcli.services.initialization_service import InitializationResult


class StartupTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.config = self.enterContext(patch("workflowcli.cli.DatabaseConfig.from_environment"))
        self.connect = self.enterContext(patch("workflowcli.cli.psycopg.connect"))
        self.conn = self.connect.return_value.__enter__.return_value
        self.wizard = self.enterContext(patch("workflowcli.cli.InitWizard"))
        self.wizard.return_value.run.return_value = None
        self.app = self.enterContext(patch("workflowcli.cli.TaskApp"))
        self.admin = self.enterContext(patch("workflowcli.cli.AdminRepository"))
        self.projects = self.enterContext(patch("workflowcli.cli.ProjectService"))
        self.project_service = self.projects.return_value
        self.output = self.enterContext(patch("sys.stdout", new_callable=io.StringIO))

    def data(self):
        return InitData("Projeto", "projeto", "Nome", "n@example.com", "nome", "gestor", self.root)

    def test_missing_marker_opens_wizard_and_cancel_does_not_create_anything(self):
        self.admin.return_value.catalog_exists.return_value = False
        open_project(self.root)
        self.wizard.assert_called_once_with(self.root, show_splash=False)
        self.app.assert_not_called()
        self.assertIsNone(find_context(self.root))
        self.assertIn("Inicialização cancelada", self.output.getvalue())

    def test_missing_catalog_and_old_marker_start_wizard_then_open_new_project(self):
        old = ProjectContext(99, "antigo")
        write_context(self.root, old)
        self.admin.return_value.catalog_exists.return_value = False
        self.wizard.return_value.run.return_value = self.data()
        context = ProjectContext(1, "projeto")
        self.project_service.get.return_value = Project(1, "Projeto", "projeto", str(self.root), None)
        with patch("workflowcli.cli.init_project", return_value=context) as create:
            open_project(self.root)
        create.assert_called_once_with(self.data())
        self.wizard.assert_called_once_with(self.root, show_splash=False)
        self.app.assert_called_once_with(self.conn, context, project_name="Projeto")
        self.app.return_value.run.assert_called_once_with()

    def test_removed_project_with_existing_catalog_starts_wizard(self):
        write_context(self.root, ProjectContext(99, "antigo"))
        self.admin.return_value.catalog_exists.return_value = True
        self.project_service.find.return_value = None
        open_project(self.root)
        self.wizard.assert_called_once_with(self.root, show_splash=False)
        self.app.assert_not_called()

    def test_valid_project_opens_without_wizard_or_setup(self):
        context = ProjectContext(3, "projeto")
        write_context(self.root, context)
        self.admin.return_value.catalog_exists.return_value = True
        self.project_service.find.return_value = Project(3, "Projeto", "projeto", str(self.root), None)
        open_project(self.root)
        self.app.assert_called_once_with(self.conn, context, project_name="Projeto")
        self.wizard.assert_not_called()

    def test_missing_marker_recovers_existing_project_instead_of_duplicating(self):
        self.admin.return_value.catalog_exists.return_value = True
        self.project_service.find_by_root.return_value = Project(3, "Projeto", "projeto", str(self.root), None)
        open_project(self.root)
        context = ProjectContext(3, "projeto")
        self.assertEqual(find_context(self.root), (self.root, context))
        self.wizard.assert_not_called()
        self.app.assert_called_once_with(self.conn, context, project_name="Projeto")

    def test_denied_access_does_not_initialize_or_replace_marker(self):
        context = ProjectContext(3, "projeto")
        write_context(self.root, context)
        self.admin.return_value.catalog_exists.return_value = True
        self.project_service.find.side_effect = PermissionError("negado")
        with self.assertRaises(PermissionError):
            open_project(self.root)
        self.assertEqual(find_context(self.root), (self.root, context))
        self.wizard.assert_not_called()
        self.app.assert_not_called()

    def test_database_connection_error_does_not_start_initialization(self):
        self.connect.side_effect = psycopg.OperationalError("Conexão recusada")
        with self.assertRaises(psycopg.OperationalError):
            open_project(self.root)
        self.wizard.assert_not_called()
        self.app.assert_not_called()

    def test_cancel_after_drop_preserves_stale_marker_without_writing_ddl(self):
        old = ProjectContext(99, "antigo")
        write_context(self.root, old)
        before = marker_path(self.root).read_bytes()
        self.admin.return_value.catalog_exists.return_value = False
        open_project(self.root)
        self.assertEqual(marker_path(self.root).read_bytes(), before)
        self.app.assert_not_called()

    def test_explicit_init_prepares_missing_catalog_and_replaces_only_stale_marker(self):
        write_context(self.root, ProjectContext(99, "antigo"))
        conn = MagicMock()
        initialization_result = InitializationResult(ProjectContext(11, "projeto"), "Projeto", True)
        with patch("workflowcli.cli.connection") as connection, patch("workflowcli.cli.InitializationService") as initialization:
            connection.return_value.__enter__.return_value = conn
            initialization.return_value.create_project.return_value = initialization_result
            result = init_project(self.data())
        self.assertEqual(result, ProjectContext(11, "projeto"))
        self.assertEqual(find_context(self.root), (self.root, result))
        self.assertEqual(
            initialization.return_value.create_project.call_args.kwargs["existing_context"],
            ProjectContext(99, "antigo"),
        )

    def test_stale_parent_marker_initializes_at_original_project_root(self):
        write_context(self.root, ProjectContext(99, "antigo"))
        child = self.root / "src"
        child.mkdir()
        self.admin.return_value.catalog_exists.return_value = False
        open_project(child)
        self.wizard.assert_called_once_with(self.root, show_splash=False)
