from dataclasses import replace
import unittest
from unittest.mock import MagicMock, patch

from textual.widgets import Button, DataTable, Input, Static, TabbedContent, TextArea

from workflowcli.models.project import Project
from workflowcli.projects_ui import ConfirmProjectDelete, ProjectEditor, ProjectsPanel
from workflowcli.services.project_service import ProjectService
from workflowcli.services.task_service import TaskService
from workflowcli.tui import TaskApp


FIRST = Project(1, "Projeto aberto", "primeiro", "/tmp/primeiro", "Descrição original")
SECOND = Project(2, "Segundo projeto", "segundo", "/tmp/segundo", None)


def application(projects=None):
    rows = [FIRST, SECOND] if projects is None else list(projects)
    service = MagicMock(spec=ProjectService)
    service.list_projects.side_effect = lambda: list(rows)
    service.get.side_effect = lambda context: next(p for p in rows if p.context == context)

    def update(context, **values):
        project = replace(service.get(context), **values)
        rows[:] = [project if p.context == context else p for p in rows]
        return project

    def delete(context, confirmation):
        if confirmation != service.get(context).confirmation:
            raise ValueError("Confirmação incorreta")
        rows[:] = [p for p in rows if p.context != context]

    service.update.side_effect = update
    service.delete.side_effect = delete
    app = TaskApp(MagicMock(), FIRST.context, FIRST.name)
    app.service = MagicMock(spec=TaskService)
    app.service.list_tasks.return_value = []
    app.service.task_choices.return_value = ([], [])
    return app, service


class ProjectsUiTests(unittest.IsolatedAsyncioTestCase):
    async def open_projects(self, app, pilot):
        await pilot.pause()
        app.query_one("#main-tabs", TabbedContent).active = "projects-tab"
        await pilot.pause()

    async def test_edit_updates_header_and_selection_and_preserves_fields_after_error(self):
        app, service = application()
        save = service.update.side_effect
        service.update.side_effect = ValueError("Nome inválido")
        with patch("workflowcli.tui.ProjectService", return_value=service):
            async with app.run_test(size=(100, 36)) as pilot:
                await self.open_projects(app, pilot)
                await pilot.click("#project-edit")
                self.assertIsInstance(app.screen, ProjectEditor)
                app.screen.query_one("#project-name-input", Input).value = "Nome atualizado"
                app.screen.query_one("#project-description", TextArea).load_text("Descrição revisada")
                await pilot.press("ctrl+s")
                self.assertIsInstance(app.screen, ProjectEditor)
                self.assertEqual(app.screen.query_one("#project-name-input", Input).value, "Nome atualizado")
                self.assertIn("Nome inválido", str(app.screen.query_one("#project-editor-error", Static).render()))
                service.update.side_effect = save
                await pilot.press("ctrl+s")
                self.assertNotIsInstance(app.screen, ProjectEditor)
                self.assertEqual(app.project_name, "Nome atualizado")
                self.assertEqual(str(app.query_one("#project-name", Static).render()), "Nome atualizado")
                self.assertEqual(app.query_one(ProjectsPanel).selected_project().id, FIRST.id)
                self.assertIn("Descrição revisada", str(app.query_one("#projects-preview", Static).render()))

    async def test_wrong_confirmation_cancel_and_global_shortcuts_cannot_delete_project(self):
        app, service = application()
        with patch("workflowcli.tui.ProjectService", return_value=service):
            async with app.run_test(size=(80, 24)) as pilot:
                await self.open_projects(app, pilot)
                await pilot.click("#project-delete")
                self.assertIsInstance(app.screen, ConfirmProjectDelete)
                self.assertEqual(app.focused.id, "project-delete-cancel")
                app.screen.query_one("#project-delete-text", Input).value = "EXCLUIR outro"
                await pilot.pause()
                self.assertTrue(app.screen.query_one("#project-delete-confirm", Button).disabled)
                await pilot.press("f1", "f3", "f4", "q")
                self.assertIsInstance(app.screen, ConfirmProjectDelete)
                await pilot.press("escape")
                service.delete.assert_not_called()
                self.assertEqual(app.query_one("#projects-table", DataTable).row_count, 2)

    async def test_deleting_other_project_refreshes_list_and_keeps_session(self):
        app, service = application()
        with patch("workflowcli.tui.ProjectService", return_value=service):
            async with app.run_test(size=(80, 24)) as pilot:
                await self.open_projects(app, pilot)
                app.query_one("#projects-table", DataTable).move_cursor(row=1)
                await pilot.pause()
                await pilot.click("#project-delete")
                app.screen.query_one("#project-delete-text", Input).value = SECOND.confirmation
                await pilot.pause()
                await pilot.click("#project-delete-confirm")
                service.delete.assert_called_once_with(SECOND.context, SECOND.confirmation)
                self.assertNotIsInstance(app.screen, ConfirmProjectDelete)
                self.assertEqual(app.query_one("#projects-table", DataTable).row_count, 1)
                self.assertEqual(app.context, FIRST.context)
                self.assertEqual(app.query_one("#main-tabs", TabbedContent).active, "projects-tab")

    async def test_delete_error_keeps_dialog_and_active_delete_exits_without_refreshing_tasks(self):
        app, service = application()
        remove = service.delete.side_effect
        service.delete.side_effect = PermissionError("Sem permissão")
        with patch("workflowcli.tui.ProjectService", return_value=service):
            async with app.run_test(size=(80, 24)) as pilot:
                await self.open_projects(app, pilot)
                await pilot.click("#project-delete")
                app.screen.query_one("#project-delete-text", Input).value = FIRST.confirmation
                await pilot.pause()
                await pilot.click("#project-delete-confirm")
                self.assertIsInstance(app.screen, ConfirmProjectDelete)
                self.assertIn("Sem permissão", str(app.screen.query_one("#project-delete-error", Static).render()))
                service.delete.side_effect = remove
                before = app.service.list_tasks.call_count
                await pilot.pause(0.25)
                await pilot.click("#project-delete-confirm")
                await pilot.pause()
                self.assertTrue(app._exit)
                self.assertEqual(app.service.list_tasks.call_count, before)

    async def test_small_terminal_keeps_controls_visible_through_resize(self):
        app, service = application()
        with patch("workflowcli.tui.ProjectService", return_value=service):
            async with app.run_test(size=(100, 36)) as pilot:
                await self.open_projects(app, pilot)
                await pilot.click("#project-edit")
                await pilot.resize_terminal(60, 20)
                await pilot.pause()
                for name in ("project-editor-cancel", "project-editor-save"):
                    self.assertLessEqual(app.screen.query_one(f"#{name}").region.bottom, 20)
                await pilot.press("escape")
                await pilot.click("#project-delete")
                for name in ("project-delete-text", "project-delete-cancel", "project-delete-confirm"):
                    self.assertLessEqual(app.screen.query_one(f"#{name}").region.bottom, 20)
                await pilot.press("escape")
                for name in ("project-open", "project-edit", "project-delete", "projects-refresh", "projects-message"):
                    region = app.query_one(f"#{name}").region
                    self.assertLessEqual(region.right, 60)
                    self.assertLessEqual(region.bottom, 20)

    async def test_empty_or_failed_list_disables_actions(self):
        app, service = application([])
        with patch("workflowcli.tui.ProjectService", return_value=service):
            async with app.run_test(size=(80, 24)) as pilot:
                await self.open_projects(app, pilot)
                for name in ("project-open", "project-edit", "project-delete"):
                    self.assertTrue(app.query_one(f"#{name}", Button).disabled)
                service.list_projects.side_effect = RuntimeError("Falha ao consultar")
                await pilot.click("#projects-refresh")
                self.assertIn("Falha ao consultar", str(app.query_one("#projects-message", Static).render()))
                self.assertEqual(app.query_one("#projects-table", DataTable).row_count, 0)
