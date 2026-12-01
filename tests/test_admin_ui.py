import unittest
from unittest.mock import MagicMock, patch

from textual.app import App, ComposeResult
from textual.widgets import Button, DataTable, Footer, Static, TabbedContent, TabPane

from workflowcli.admin_ui import AdminApp, AdminPanel, ConfirmDatabaseDrop
from workflowcli.context import ProjectContext
from workflowcli.services.admin_service import AdminService, DatabaseState
from workflowcli.services.task_service import TaskService
from workflowcli.tui import TaskApp
from workflowcli.ui import BASE_CSS, configure_theme


CONTEXT = ProjectContext(3, "trabalho")
TABLES = [("trabalho", "dependencia_tarefa"), ("public", "participante_projeto")]


def admin_service():
    service = MagicMock(spec=AdminService)
    service.state.return_value = DatabaseState("workflowcli", True, 2, TABLES)
    service.setup.return_value = service.state.return_value
    service.seed.return_value = CONTEXT, 0
    return service


class TabbedAdminApp(App):
    """Starts the panel hidden, with the same surrounding space as the main TUI."""
    CSS = BASE_CSS + "#topbar { height: 3; }"

    def __init__(self, service):
        super().__init__()
        configure_theme(self)
        self.service = service

    def compose(self) -> ComposeResult:
        yield Static("workflowCLI", id="topbar")
        with TabbedContent(initial="tasks-tab"):
            with TabPane("Tarefas", id="tasks-tab"):
                yield Static("Tarefas")
            with TabPane("Banco", id="admin-tab"):
                yield AdminPanel(self.service, CONTEXT)
        yield Footer()


class AdminUiTests(unittest.IsolatedAsyncioTestCase):
    async def test_nested_settings_keeps_database_controls_reachable_on_small_terminal(self):
        tasks = MagicMock(spec=TaskService)
        tasks.list_tasks.return_value = []
        with patch("workflowcli.tui.TaskService", return_value=tasks):
            app = TaskApp(MagicMock(), CONTEXT)
        app.admin_service = admin_service()
        async with app.run_test(size=(60, 20)) as pilot:
            await pilot.press("f4")
            await pilot.pause()
            panel = app.query_one(AdminPanel)
            for name in ("admin-message", "admin-table", "admin-refresh", "admin-drop"):
                widget = panel.query_one(f"#{name}")
                widget.scroll_visible(animate=False, immediate=True)
                await pilot.pause()
                region = widget.region
                self.assertGreater(region.height, 0)
                self.assertGreaterEqual(region.y, panel.region.y)
                self.assertLessEqual(region.bottom, panel.region.bottom)
            self.assertEqual(app.query_one("#main-tabs", TabbedContent).active, "settings-tab")
            self.assertEqual(app.query_one("#settings-sections", TabbedContent).active, "admin-tab")
            await pilot.press("f2")
            await pilot.pause()
            self.assertEqual(app.query_one("#settings-sections", TabbedContent).active, "appearance-tab")

    async def test_hidden_tab_reload_does_not_cache_clipped_columns_until_hover(self):
        app = TabbedAdminApp(admin_service())
        async with app.run_test(size=(100, 36)) as pilot:
            app.query_one(TabbedContent).active = "admin-tab"
            await pilot.pause()
            panel = app.query_one(AdminPanel)
            table = panel.query_one(DataTable)
            panel.load_state()
            # A frame rendered before Textual's idle measurement used to cache
            # six-character columns; hover repainted only the highlighted row.
            immediate = table.render_line(1).text
            self.assertIn("dependencia_tarefa", immediate)
            await pilot.pause()
            before = table.render_line(1).text
            await pilot.hover(table, offset=(3, 1))
            await pilot.pause()
            during = table.render_line(1).text
            await pilot.hover("#admin-refresh")
            await pilot.pause()
            self.assertEqual(before, during)
            self.assertEqual(before, table.render_line(1).text)
            self.assertIn("participante_projeto", table.render_line(2).text)

    async def test_feedback_and_controls_remain_reachable_at_supported_sizes(self):
        for size in ((100, 36), (80, 24), (60, 20)):
            with self.subTest(size=size):
                app = TabbedAdminApp(admin_service())
                async with app.run_test(size=size) as pilot:
                    app.query_one(TabbedContent).active = "admin-tab"
                    await pilot.pause()
                    panel = app.query_one(AdminPanel)
                    await pilot.click("#admin-seed")
                    message = panel.query_one("#admin-message", Static)
                    self.assertIn("nenhuma tarefa nova", str(message.render()))
                    self.assertIn("trabalho", str(message.render()))
                    for name in ("admin-message", "admin-table", "admin-refresh", "admin-drop", "admin-open"):
                        widget = panel.query_one(f"#{name}")
                        widget.scroll_visible(animate=False, immediate=True)
                        await pilot.pause()
                        region = widget.region
                        self.assertGreaterEqual(region.y, panel.region.y)
                        self.assertLessEqual(region.bottom, panel.region.bottom)
                        self.assertGreaterEqual(region.x, panel.region.x)
                        self.assertLessEqual(region.right, panel.region.right)
                    self.assertTrue(list(app._notifications))

    async def test_refresh_setup_and_repeated_seed_report_the_actual_result(self):
        service = admin_service()
        app = AdminApp(service, CONTEXT)
        async with app.run_test(size=(100, 36)) as pilot:
            await pilot.pause()
            panel = app.query_one(AdminPanel)
            self.assertTrue(await pilot.click("#admin-refresh"))
            self.assertIn("Inventário atualizado: 2 tabelas", str(panel.query_one("#admin-message", Static).render()))
            await pilot.click("#admin-setup")
            service.setup.assert_called_once()
            self.assertIn("0 novas tabelas", str(panel.query_one("#admin-message", Static).render()))
            await pilot.click("#admin-seed")
            service.seed.assert_called_once_with(CONTEXT)
            self.assertIn("nenhuma tarefa nova", str(panel.query_one("#admin-message", Static).render()))

    async def test_open_and_drop_confirmation_still_work(self):
        service = admin_service()
        app = AdminApp(service, CONTEXT)
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.click("#admin-drop")
            self.assertIsInstance(app.screen, ConfirmDatabaseDrop)
            self.assertTrue(app.screen.query_one("#database-confirm-delete", Button).disabled)
            await pilot.press("escape")
            service.drop_all.assert_not_called()
            await pilot.click("#admin-open")
            await pilot.pause()
        self.assertEqual(app.return_value, CONTEXT)

    async def test_failed_action_shows_error_in_panel_and_notification(self):
        service = admin_service()
        service.setup.side_effect = RuntimeError("Falha ao preparar estrutura")
        app = AdminApp(service, CONTEXT)
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.click("#admin-setup")
            message = app.query_one("#admin-message", Static)
            self.assertTrue(message.has_class("error"))
            self.assertIn("Falha ao preparar", str(message.render()))
            self.assertTrue(list(app._notifications))

    async def test_main_app_keeps_bank_feedback_and_open_navigates_to_tasks(self):
        connection = MagicMock()
        connection.execute.return_value.fetchone.return_value = ("Trabalho",)
        tasks = MagicMock(spec=TaskService)
        tasks.list_tasks.return_value = []
        tasks.task_choices.return_value = ([], [])
        service = admin_service()
        with patch("workflowcli.tui.TaskService", return_value=tasks):
            app = TaskApp(connection, CONTEXT, "Trabalho")
            app.admin_service = service
            async with app.run_test(size=(80, 24)) as pilot:
                await pilot.press("f4")
                await pilot.click("#admin-seed")
                self.assertEqual(app.query_one("#main-tabs", TabbedContent).active, "settings-tab")
                self.assertEqual(app.query_one("#settings-sections", TabbedContent).active, "admin-tab")
                self.assertIn("nenhuma tarefa nova", str(app.query_one("#admin-message", Static).render()))
                service.seed.assert_called_once_with(CONTEXT)
                await pilot.click("#admin-open")
                self.assertEqual(app.query_one("#main-tabs", TabbedContent).active, "tasks-tab")
                self.assertEqual(app.project_name, "Trabalho")
