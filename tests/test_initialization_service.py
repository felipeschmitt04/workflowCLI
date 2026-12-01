from datetime import datetime
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from workflowcli.context import ProjectContext
from workflowcli.models.project import Project
from workflowcli.repositories.participant_repository import ParticipantRepository
from workflowcli.repositories.task_repository import TaskRepository
from workflowcli.services.initialization_service import InitializationService


class InitializationServiceTests(unittest.TestCase):
    def setUp(self):
        self.connection = MagicMock()
        self.service = InitializationService(self.connection)
        self.service.admin = MagicMock()
        self.service.participants = MagicMock()
        self.service.projects = MagicMock()
        self.service.admin.catalog_exists.return_value = True

    def test_create_project_normalizes_and_coordinates_repositories(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            previous = ProjectContext(99, "antigo")
            project = Project(11, "Projeto", "projeto", str(root.resolve()), "Descrição")
            self.service.projects.find_by_root.return_value = None
            self.service.projects.exists.return_value = False
            self.service.participants.upsert_current_identity.return_value = 7
            self.service.projects.create.return_value = project

            result = self.service.create_project(
                root=root,
                project_name="  Projeto  ",
                schema="projeto",
                participant_name="  Nome  ",
                participant_email="  n@example.com  ",
                participant_username="  nome  ",
                role="gestor",
                description="  Descrição  ",
                existing_context=previous,
            )

        self.assertEqual(result.context, project.context)
        self.assertTrue(result.replace_marker)
        self.service.participants.upsert_current_identity.assert_called_once_with(
            "Nome", "n@example.com", "nome"
        )
        self.service.projects.create.assert_called_once_with(
            name="Projeto",
            schema="projeto",
            root=project.root,
            description="Descrição",
        )
        self.service.participants.add_membership.assert_called_once_with(7, 11, "gestor")
        self.service.projects.provision.assert_called_once_with(project.context)

    def test_missing_catalog_is_prepared_before_project_transaction(self):
        self.service.admin.catalog_exists.return_value = False
        with patch("workflowcli.services.initialization_service.AdminService") as admin:
            self.service.ensure_catalog()
        admin.assert_called_once_with(self.connection)
        admin.return_value.setup.assert_called_once_with()

    def test_recover_validates_access_and_reports_marker_replacement(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            old = ProjectContext(99, "antigo")
            project = Project(11, "Projeto", "projeto", str(root), None)
            self.service.projects.find_by_root.return_value = project
            self.service.projects.exists.return_value = False
            with patch("workflowcli.services.initialization_service.validate_access") as access:
                result = self.service.recover_project(root, old)
        access.assert_called_once_with(self.connection, project.context)
        self.assertEqual(result.context, project.context)
        self.assertTrue(result.replace_marker)


class RepositoryRegressionTests(unittest.TestCase):
    def test_participant_create_requires_returned_identifier(self):
        connection = MagicMock()
        cursor = connection.cursor.return_value.__enter__.return_value
        cursor.fetchone.return_value = None
        with self.assertRaisesRegex(RuntimeError, "não retornou"):
            ParticipantRepository(connection).create("Nome", "n@example.com", "nome")

    def test_get_task_executes_direct_query_for_project_and_identifier(self):
        connection = MagicMock()
        cursor = connection.cursor.return_value.__enter__.return_value
        cursor.fetchone.return_value = (
            5,
            "Tarefa",
            None,
            datetime.now().astimezone(),
            None,
            None,
            1,
            "pendente",
            1,
            "baixa",
            None,
            None,
            None,
            None,
            3,
            "pending",
            None,
            None,
            [],
            False,
        )
        task = TaskRepository(connection, "projeto").get_task(task_id=5, project_id=3)
        query, parameters = cursor.execute.call_args_list[1].args
        self.assertIn("t.id_tarefa = %s", query)
        self.assertEqual(parameters, (3, 5))
        self.assertEqual((task.id, task.project_id), (5, 3))

    def test_current_database_identity_is_reused_during_another_init(self):
        connection = MagicMock()
        cursor = connection.cursor.return_value.__enter__.return_value
        cursor.fetchone.side_effect = [(7,), (7,)]

        identifier = ParticipantRepository(connection).upsert_current_identity(
            "Nome atualizado", "novo@example.com", "novo_usuario"
        )

        self.assertEqual(identifier, 7)
        statements = [call.args[0] for call in cursor.execute.call_args_list]
        self.assertIn("WHERE usuario_banco = session_user", statements[0])
        self.assertIn("UPDATE public.participante", statements[1])
        self.assertNotIn("INSERT INTO", statements[1])
