from dataclasses import replace
from datetime import date, datetime, timezone
import os
from pathlib import Path
import unittest
from unittest.mock import MagicMock, patch

from textual.widgets import Button, DataTable, Input, Static, TextArea

from workflowcli.context import ProjectContext
from workflowcli.init_wizard import InitWizard
from workflowcli.models.task import Task, TaskLabel
from workflowcli.services.task_service import TaskService
from workflowcli.splash import LOGO_LINES, LogoSplash, SplashApp, SplashRenderer
from workflowcli.tui import ConfirmDelete, TaskApp, TaskEditor


STATUSES = [("pendente", 10), ("em andamento", 20), ("concluída", 30)]
PRIORITIES = [("baixa", 40), ("média", 50), ("alta", 60)]
TASK = Task(
    id=1, title="Preparar apresentação", description="Organizar demonstração",
    created_at=datetime(2026, 11, 13, tzinfo=timezone.utc), due_date=date(2026, 12, 1),
    completed_at=None, status_id=10, status_name="pendente", priority_id=60,
    priority_name="alta", category_id=7, checkpoint_id=8, responsible_id=9,
    responsible_name="Maria", project_id=1,
)


def task_app(tasks=None):
    app = TaskApp(MagicMock(), ProjectContext(1, "teste"), "Projeto de banco de dados")
    app.service = MagicMock(spec=TaskService)
    app.service.list_tasks.return_value = [TASK] if tasks is None else tasks
    app.service.task_choices.return_value = (STATUSES, PRIORITIES)
    return app


class SplashTests(unittest.TestCase):
    def test_streams_enter_from_all_four_edges_and_follow_curves(self):
        snakes = SplashRenderer().layout(120, 40)
        self.assertEqual(len(snakes), 11)
        for index, snake in enumerate(snakes):
            x, y = snake.points[0]
            if index % 4 == 0:
                self.assertEqual(y, 0)
            elif index % 4 == 1:
                self.assertEqual(x, 119)
            elif index % 4 == 2:
                self.assertEqual(y, 39)
            else:
                self.assertEqual(x, 0)
            tx, ty = snake.points[80]
            self.assertTrue(any(abs((px - x) * (ty - y) - (py - y) * (tx - x)) > 0.1 for px, py in snake.points[1:80]))

    def test_completed_wordmark_has_all_letters_and_no_remaining_trails(self):
        frame = SplashRenderer().render(80, 24, 1).plain
        top, left = (24 - 9) // 2, (80 - len(LOGO_LINES[0])) // 2
        for index, line in enumerate(LOGO_LINES):
            self.assertEqual(frame.splitlines()[top + index][left:left + len(line)], line)
        self.assertFalse(any(char in frame for char in "░▒▓"))
        self.assertIn("workflowCLI", SplashRenderer().render(40, 8, 1).plain)

    def test_frames_fit_terminal_and_are_deterministic(self):
        renderer = SplashRenderer()
        for width, height in ((1, 1), (40, 8), (80, 24), (120, 40)):
            for progress in (0, 0.25, 0.6, 1):
                with self.subTest(width=width, height=height, progress=progress):
                    text = renderer.render(width, height, progress).plain
                    self.assertLessEqual(len(text.splitlines()), height)
                    self.assertTrue(all(len(line) <= width for line in text.splitlines()))
                    self.assertEqual(text, renderer.render(width, height, progress).plain)
        self.assertIn("█", renderer.render(80, 24, 1).plain)


class WizardTests(unittest.IsolatedAsyncioTestCase):
    async def test_central_startup_does_not_repeat_in_wizard(self):
        app = InitWizard(Path("/tmp/projeto"), show_splash=False)
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            self.assertEqual(app.step, 0)
            self.assertTrue(app.query_one(LogoSplash).finished)
            self.assertTrue(app.query_one("#splash-container").has_class("hidden"))

    async def test_standalone_splash_can_be_skipped_and_stops_timer(self):
        app = SplashApp()
        async with app.run_test(size=(80, 24)) as pilot:
            splash = app.query_one(LogoSplash)
            await pilot.press("x")
            self.assertTrue(splash.finished)

    async def test_splash_skip_does_not_type_into_form_and_stops_timer(self):
        app = InitWizard(Path("/tmp/projeto"))
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.press("x")
            await pilot.pause()
            self.assertEqual(app.step, 0)
            self.assertEqual(app.value("project-name"), "")
            self.assertTrue(app.query_one(LogoSplash).finished)
            self.assertEqual(app.focused.id, "project-name")

    async def test_wizard_validates_preserves_edits_and_returns_data(self):
        app = InitWizard(Path("/tmp/projeto"))
        with patch.dict(os.environ, {"WORKFLOWCLI_NO_ANIMATION": "1"}):
            async with app.run_test(size=(100, 36)) as pilot:
                await pilot.pause()
                app.next_step()
                self.assertEqual(app.step, 0)
                app.query_one("#project-name", Input).value = "Gestão de tarefas"
                await pilot.pause()
                self.assertEqual(app.value("schema-name"), "gestao_de_tarefas")
                app.query_one("#schema-name", Input).value = "meu_schema"
                description = "Sistema de tarefas [da equipe].\nDescrição com acentuação e 'aspas'."
                app.query_one("#project-description", TextArea).load_text(description)
                await pilot.pause()
                app.query_one("#project-name", Input).value = "Projeto final"
                await pilot.pause()
                self.assertEqual(app.value("schema-name"), "meu_schema")
                await pilot.click("#next")
                self.assertEqual(app.step, 1)
                app.query_one("#participant-name", Input).value = "Maria"
                app.query_one("#participant-username", Input).value = "maria"
                app.query_one("#participant-email", Input).value = "inválido"
                await pilot.press("ctrl+n")
                self.assertEqual(app.step, 1)
                app.query_one("#participant-email", Input).value = "maria@example.com"
                await pilot.press("ctrl+n")
                self.assertEqual(app.step, 2)
                self.assertIn(description, str(app.query_one("#review", Static).render()))
                await pilot.press("ctrl+b")
                self.assertEqual(app.value("participant-email"), "maria@example.com")
                await pilot.press("ctrl+n")
                await pilot.click("#next")
        self.assertEqual(app.return_value.project_name, "Projeto final")
        self.assertEqual(app.return_value.schema_name, "meu_schema")
        self.assertEqual(app.return_value.participant_email, "maria@example.com")
        self.assertEqual(app.return_value.project_description, description)

    async def test_optional_project_description_keeps_multiline_input_and_navigation_on_small_terminal(self):
        app = InitWizard(Path("/tmp/projeto"), show_splash=False)
        async with app.run_test(size=(60, 20)) as pilot:
            app.query_one("#project-name", Input).value = "Projeto"
            await pilot.pause()
            description = app.query_one("#project-description", TextArea)
            description.focus()
            await pilot.press("a", "enter", "b")
            self.assertEqual(app.step, 0)
            self.assertEqual(description.text, "a\nb")
            await pilot.press("ctrl+n")
            self.assertEqual(app.step, 1)
            await pilot.press("ctrl+b")
            self.assertEqual(description.text, "a\nb")
            self.assertLessEqual(app.query_one("#next", Button).region.bottom, 20)
            description.load_text("   \n  ")
            app.confirm()
        self.assertIsNone(app.return_value.project_description)

    async def test_small_terminal_keeps_buttons_accessible(self):
        app = InitWizard(Path("/tmp/projeto"))
        with patch.dict(os.environ, {"WORKFLOWCLI_NO_ANIMATION": "1"}):
            async with app.run_test(size=(60, 20)) as pilot:
                await pilot.pause()
                self.assertTrue(app.has_class("narrow"))
                await pilot.click("#cancel")
                self.assertIsNone(app.return_value)

    async def test_animation_finishes_and_starts_form_once(self):
        app = InitWizard(Path("/tmp/projeto"))
        async with app.run_test(size=(80, 24)) as pilot:
            splash = app.query_one(LogoSplash)
            splash.started_at -= splash.renderer.duration + 0.1
            splash.render_frame()
            await pilot.pause()
            self.assertEqual(app.step, 0)
            app.query_one("#project-name", Input).value = "Preservado"
            app.on_logo_splash_finished()
            self.assertEqual(app.value("project-name"), "Preservado")


class TaskTuiTests(unittest.IsolatedAsyncioTestCase):
    async def test_labels_render_with_stored_colors_and_can_be_searched(self):
        labels = (TaskLabel(1, "Backend", "#FF8800"), TaskLabel(2, "界 Integração", None))
        task = replace(TASK, labels=labels)
        app = task_app([task, replace(TASK, id=2)])
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            table = app.query_one("#tasks", DataTable)
            cell = table.get_row_at(0)[5]
            self.assertIn("Backend", cell.plain)
            self.assertIn("界 Integração", cell.plain)
            self.assertEqual(cell.get_style_at_offset(app.console, 0).color.name, "#ff8800")
            self.assertEqual(table.cursor_foreground_priority, "renderable")
            self.assertGreaterEqual(table.ordered_columns[5].width, cell.cell_len)
            self.assertIn("Backend", str(app.query_one("#detail-labels", Static).render()))
            app.query_one("#search", Input).value = "backend"
            await pilot.pause()
            self.assertEqual([task.id for task in app.visible_tasks], [1])
            await pilot.resize_terminal(80, 24)
            await pilot.pause()
            self.assertEqual(table.get_row_at(0)[5].plain, cell.plain)

    async def test_search_status_filter_and_empty_state(self):
        done = replace(TASK, id=2, title="Entregar relatório", status_id=30, status_name="concluída", status_stage="done")
        app = task_app([TASK, done])
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            app.query_one("#search", Input).value = "relatório"
            await pilot.pause()
            self.assertEqual([t.id for t in app.visible_tasks], [2])
            app.action_clear_search()
            await pilot.click("#filter-pending")
            self.assertEqual([t.id for t in app.visible_tasks], [1])
            app.query_one("#search", Input).value = "inexistente"
            await pilot.pause()
            self.assertEqual(app.query_one("#tasks", DataTable).row_count, 0)
            self.assertFalse(app.query_one("#empty").has_class("hidden"))

    async def test_search_covers_metadata_without_requiring_accents_and_mine_filter(self):
        mine = replace(
            TASK, assigned_to_current_user=True, category_name="Documentação",
            checkpoint_name="Entrega final", status_name="Em revisão",
        )
        other = replace(TASK, id=2, title="Outra tarefa", responsible_id=10, responsible_name="João")
        app = task_app([mine, other])
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            for query in ("documentacao", "entrega final", "em revisao", "#1"):
                app.query_one("#search", Input).value = query
                await pilot.pause()
                self.assertEqual([task.id for task in app.visible_tasks], [1])
            app.action_clear_search()
            await pilot.click("#filter-mine")
            self.assertEqual([task.id for task in app.visible_tasks], [1])

    async def test_status_advances_without_opening_editor_and_reports_blocker(self):
        app = task_app()
        app.service.change_status.side_effect = [None, ValueError("dependências bloqueadoras")]
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            await pilot.press("s")
            app.service.change_status.assert_called_once_with(TASK.id, 20)
            self.assertNotIsInstance(app.screen, TaskEditor)
            await pilot.click("#advance-status")
            self.assertIn("dependências bloqueadoras", str(app.query_one("#message", Static).render()))
            self.assertTrue(app.query_one("#message").has_class("error"))

    async def test_create_uses_database_choices_and_keeps_form_after_failure(self):
        app = task_app([])
        app.service.create_task.side_effect = [RuntimeError("Falha temporária"), TASK]
        async with app.run_test(size=(100, 36)) as pilot:
            await pilot.press("n")
            self.assertIsInstance(app.screen, TaskEditor)
            app.screen.query_one("#title", Input).value = "Nova tarefa"
            app.screen.query_one("#description", TextArea).load_text("Detalhes")
            app.screen.query_one("#due-date", Input).value = "31/12/2026"
            await pilot.press("ctrl+s")
            self.assertIsInstance(app.screen, TaskEditor)
            self.assertEqual(app.screen.query_one("#title", Input).value, "Nova tarefa")
            await pilot.press("ctrl+s")
            self.assertNotIsInstance(app.screen, TaskEditor)
            self.assertEqual(app.service.create_task.call_args.kwargs, {
                "title": "Nova tarefa", "description": "Detalhes", "due_date": date(2026, 12, 31),
                "status_id": 10, "priority_id": 40, "responsible_id": None,
                "category_id": None, "checkpoint_id": None,
            })

    async def test_edit_preserves_associations(self):
        app = task_app()
        async with app.run_test(size=(100, 36)) as pilot:
            await pilot.press("enter")
            self.assertIsInstance(app.screen, TaskEditor)
            app.screen.query_one("#title", Input).value = "Atualizada"
            await pilot.press("ctrl+s")
            values = app.service.update_task.call_args.kwargs
            self.assertEqual(values["task_id"], TASK.id)
            self.assertEqual(values["category_id"], TASK.category_id)
            self.assertEqual(values["checkpoint_id"], TASK.checkpoint_id)
            self.assertEqual(values["responsible_id"], TASK.responsible_id)
            self.assertEqual(values["due_date"], TASK.due_date)

    async def test_invalid_date_does_not_save(self):
        app = task_app()
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.press("n")
            app.screen.query_one("#title", Input).value = "Teste"
            app.screen.query_one("#due-date", Input).value = "31/02/2026"
            await pilot.press("ctrl+s")
            app.service.create_task.assert_not_called()
            self.assertIsInstance(app.screen, TaskEditor)
            await pilot.press("escape")

    async def test_delete_requires_confirmation_and_shows_target(self):
        app = task_app()
        async with app.run_test(size=(100, 36)) as pilot:
            await pilot.press("d")
            self.assertIsInstance(app.screen, ConfirmDelete)
            self.assertEqual(app.focused.id, "cancel")
            await pilot.press("escape")
            app.service.delete_task.assert_not_called()
            await pilot.press("d")
            await pilot.click("#confirm")
            app.service.delete_task.assert_called_once_with(TASK.id)

    async def test_empty_small_dashboard_can_create_task(self):
        app = task_app([])
        async with app.run_test(size=(60, 20)) as pilot:
            await pilot.press("f")
            self.assertEqual(app.active_filter, "pending")
            await pilot.press("n")
            self.assertIsInstance(app.screen, TaskEditor)
            save = app.screen.query_one("#editor-save", Button)
            self.assertLessEqual(save.region.bottom, 20)
            await pilot.press("escape")
            await pilot.press("d")
            app.service.delete_task.assert_not_called()

    async def test_resize_with_editor_open_keeps_form_and_buttons_accessible(self):
        app = task_app()
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.press("e")
            app.screen.query_one("#title", Input).value = "Edição preservada"
            await pilot.resize_terminal(60, 20)
            await pilot.pause()
            self.assertIsInstance(app.screen, TaskEditor)
            self.assertEqual(app.screen.query_one("#title", Input).value, "Edição preservada")
            self.assertLessEqual(app.screen.query_one("#editor-save", Button).region.bottom, 20)
            app.screen.query_one("#editor-cancel", Button).focus()
            await pilot.press("n")
            self.assertEqual(len(app.screen_stack), 2)
            await pilot.press("escape")
