from contextlib import contextmanager
import unittest
from unittest.mock import MagicMock, patch

from workflowcli.context import ProjectContext
from workflowcli.services.task_details_service import TaskDetailsService
from workflowcli.services.task_service import TaskService


class TransactionConnection:
    def __init__(self):
        self.commits = 0
        self.rollbacks = 0
        self.active = False

    @contextmanager
    def transaction(self):
        self.active = True
        try:
            yield
        except BaseException:
            self.rollbacks += 1
            raise
        else:
            self.commits += 1
        finally:
            self.active = False


class TaskServiceTests(unittest.TestCase):
    def setUp(self):
        self.conn = TransactionConnection()
        self.context = ProjectContext(1, "teste")
        self.service = TaskService(self.conn, self.context)
        self.service.repository = MagicMock()
        self.access = patch("workflowcli.services.task_service.validate_access")
        self.validate_access = self.access.start()
        self.addCleanup(self.access.stop)

    def test_write_operations_finish_their_transactions(self):
        self.service.create_task(title=" Nova ", status_id=1, priority_id=1)
        self.service.update_task(task_id=1, title="Editada", status_id=2, priority_id=1)
        self.service.delete_task(1)
        self.assertEqual(self.conn.commits, 3)
        self.assertEqual(self.validate_access.call_count, 3)
        self.assertFalse(self.conn.active)
        self.assertEqual(self.service.repository.create_task.call_args.kwargs["title"], "Nova")

    def test_failure_rolls_back_and_allows_retry(self):
        self.service.repository.create_task.side_effect = [RuntimeError("falha SQL"), "task"]
        with self.assertRaises(RuntimeError):
            self.service.create_task(title="Teste", status_id=1, priority_id=1)
        task = self.service.create_task(title="Teste", status_id=1, priority_id=1)
        self.assertEqual(task, "task")
        self.assertEqual((self.conn.rollbacks, self.conn.commits), (1, 1))

    def test_read_also_finishes_transaction(self):
        self.service.list_tasks()
        self.assertEqual(self.conn.commits, 1)
        self.assertFalse(self.conn.active)

    def test_form_choices_are_authorized_and_finish_transaction(self):
        self.service.task_choices()
        self.validate_access.assert_called_once_with(self.conn, self.context)
        self.service.repository.task_choices.assert_called_once_with()
        self.assertEqual(self.conn.commits, 1)

    def test_completion_is_checked_before_update(self):
        self.service.repository.ensure_completion_allowed.side_effect = ValueError("bloqueada")
        with self.assertRaisesRegex(ValueError, "bloqueada"):
            self.service.update_task(task_id=1, title="Teste", status_id=3, priority_id=1)
        self.service.repository.ensure_completion_allowed.assert_called_once_with(
            task_id=1, project_id=1, status_id=3
        )
        self.service.repository.update_task.assert_not_called()

    def test_status_can_be_changed_without_resubmitting_the_form(self):
        self.service.repository.update_status.return_value = "atualizada"
        result = self.service.change_status(4, 2)
        self.assertEqual(result, "atualizada")
        self.service.repository.ensure_completion_allowed.assert_called_once_with(
            task_id=4, project_id=1, status_id=2
        )
        self.service.repository.update_status.assert_called_once_with(
            task_id=4, project_id=1, status_id=2
        )

    def test_denied_access_never_reaches_repository(self):
        self.validate_access.side_effect = PermissionError("negado")
        for operation in (
            self.service.list_tasks,
            lambda: self.service.create_task(title="Teste", status_id=1, priority_id=1),
            lambda: self.service.update_task(task_id=1, title="Teste", status_id=1, priority_id=1),
            lambda: self.service.change_status(1, 2),
            lambda: self.service.delete_task(1),
        ):
            with self.assertRaises(PermissionError):
                operation()
        self.assertFalse(self.service.repository.mock_calls)
        self.assertEqual(self.conn.rollbacks, 5)

    def test_invalid_titles_do_not_open_transactions(self):
        for title in (" ", "a" * 201):
            with self.assertRaises(ValueError):
                self.service.create_task(title=title, status_id=1, priority_id=1)
        self.assertEqual(self.conn.commits, 0)
        self.validate_access.assert_not_called()


class TaskDependencyStatusTests(unittest.TestCase):
    def test_open_task_cannot_be_added_as_blocker_of_completed_task(self):
        connection = TransactionConnection()
        service = TaskDetailsService(connection, ProjectContext(1, "teste"))
        service.repository = MagicMock()
        service.tasks = MagicMock()
        completed = MagicMock(status_stage="done")
        open_blocker = MagicMock(status_stage="progress")
        service.tasks.get_task.side_effect = [completed, open_blocker]

        with patch("workflowcli.services.task_details_service.validate_access"):
            with self.assertRaisesRegex(ValueError, "concluída não pode depender"):
                service.save_dependency(2, 1, "incoming")

        service.repository.save_dependency.assert_not_called()
        self.assertEqual(connection.rollbacks, 1)
