import asyncio
from dataclasses import replace
from datetime import datetime, timezone
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from textual.app import App
from textual.widgets import Button, DataTable, Static, TabbedContent

from workflowcli.catalog_ui import CatalogConfirm
from workflowcli.context import ProjectContext
from workflowcli.embeddings import MODEL_KEY, DIMENSIONS
from workflowcli.models.embedding import EmbeddingInfo
from workflowcli.models.task import Task
from workflowcli.models.task_details import TaskComment, TaskDependency, TaskDetails, TaskLabel
from workflowcli.services.embedding_service import EmbeddingService, SimilarityResult, SimilarTask
from workflowcli.services.task_details_service import TaskDetailsService
from workflowcli.task_details_ui import TaskDetailsScreen
from workflowcli.ui import BASE_CSS, configure_theme


TASK = Task(id=1, title="Tarefa com vetor", description="Descrição", created_at=datetime(2026, 11, 21, 12, tzinfo=timezone.utc),
            due_date=None, completed_at=None, status_id=1, status_name="Pendente", priority_id=1, priority_name="Baixa",
            category_id=None, checkpoint_id=None, responsible_id=None, responsible_name=None, project_id=1)
MISSING = EmbeddingInfo(TASK.id, None, None, None, None, None, False)
CURRENT = EmbeddingInfo(TASK.id, 8, MODEL_KEY, DIMENSIONS, TASK.created_at, TASK.title + "\n\n" + TASK.description, True)


class DetailsApp(App):
    CSS = BASE_CSS

    def __init__(self, details):
        super().__init__()
        configure_theme(self)
        self.details = details

    def on_mount(self):
        self.push_screen(self.details)


def application(info=CURRENT):
    service = MagicMock(spec=TaskDetailsService)
    service.context = ProjectContext(1, "teste")
    service.connection = MagicMock()
    service.connection.info.get_parameters.return_value = {"dbname": "unused"}
    service.connection.info.password = None
    service.details.return_value = TaskDetails(TASK, 1, [], [], [], [], [TASK])
    details = TaskDetailsScreen(service, TASK.id)
    embeddings = MagicMock(spec=EmbeddingService)
    embeddings.info.return_value = info
    details.embedding_service = embeddings
    return DetailsApp(details), details, embeddings


class EmbeddingUiTests(unittest.IsolatedAsyncioTestCase):
    async def open_embeddings(self, screen, pilot):
        await pilot.pause()
        screen.query_one("#task-details-tabs", TabbedContent).active = "task-embedding"
        await pilot.pause()

    async def test_metadata_without_inference_shows_dates_and_stale_or_missing_status(self):
        app, screen, service = application()
        with patch("workflowcli.task_details_ui.asyncio.to_thread", new_callable=AsyncMock) as background:
            async with app.run_test(size=(80, 24)) as pilot:
                await self.open_embeddings(screen, pilot)
                text = str(screen.query_one("#embedding-fields", Static).render())
                self.assertIn("Atualizado", text)
                self.assertIn(MODEL_KEY, text)
                self.assertIn("384", text)
                self.assertIn("21/11/2026", text)
                self.assertIn(TASK.description, str(screen.query_one("#embedding-source", Static).render()))
                service.info.return_value = replace(CURRENT, current=False)
                await pilot.click("#embedding-refresh")
                self.assertIn("Desatualizado", str(screen.query_one("#embedding-fields", Static).render()))
                self.assertEqual(str(screen.query_one("#embedding-generate", Button).label), "Regenerar")
                service.info.return_value = MISSING
                await pilot.pause(0.25)
                await pilot.click("#embedding-refresh")
                self.assertIn("Ainda não gerado", str(screen.query_one("#embedding-fields", Static).render()))
                self.assertTrue(screen.query_one("#embedding-delete", Button).disabled)
                background.assert_not_called()

    async def test_generate_refreshes_metadata_and_does_not_modify_task(self):
        app, screen, service = application(MISSING)

        async def generate(*args):
            service.info.return_value = CURRENT
            return CURRENT

        with patch("workflowcli.task_details_ui.asyncio.to_thread", side_effect=generate) as background:
            async with app.run_test(size=(80, 24)) as pilot:
                await self.open_embeddings(screen, pilot)
                await pilot.click("#embedding-generate")
                await screen.workers.wait_for_complete()
                self.assertIn("Atualizado", str(screen.query_one("#embedding-fields", Static).render()))
                self.assertIn("Vetor gerado e salvo", str(screen.query_one("#embedding-message", Static).render()))
                self.assertFalse(screen.query_one("#embedding-delete", Button).disabled)
                self.assertEqual(screen.details.task, TASK)
                self.assertTrue(screen.changed)
                self.assertEqual(background.call_args.args[3], TASK.id)

    async def test_generation_and_search_cannot_overlap_and_close_requests_cancellation(self):
        app, screen, service = application()
        started, finish = asyncio.Event(), asyncio.Event()

        async def generate(*args):
            started.set()
            await finish.wait()
            return CURRENT

        with patch("workflowcli.task_details_ui.asyncio.to_thread", side_effect=generate) as background:
            async with app.run_test(size=(80, 24)) as pilot:
                await self.open_embeddings(screen, pilot)
                await pilot.click("#embedding-generate")
                await asyncio.wait_for(started.wait(), 2)
                self.assertTrue(screen.embedding_busy)
                for name in ("embedding-generate", "embedding-delete", "embedding-refresh", "similar-search"):
                    self.assertTrue(screen.query_one(f"#{name}", Button).disabled)
                tabs = screen.query_one("#task-details-tabs", TabbedContent)
                tabs.active = "task-similar"
                await pilot.pause()
                tabs.active = "task-embedding"
                await pilot.pause()
                self.assertEqual(tabs.active, "task-embedding")
                screen.search_similar()
                await pilot.pause()
                self.assertEqual(background.call_count, 1)
                await pilot.press("escape")
                self.assertTrue(screen.search_cancelled.is_set())
                self.assertFalse(screen.changed)
                service.delete.assert_not_called()

    async def test_inference_failure_keeps_previous_metadata_and_reenables_actions(self):
        app, screen, service = application()
        with patch("workflowcli.task_details_ui.asyncio.to_thread", new_callable=AsyncMock, side_effect=RuntimeError("Modelo indisponível")):
            async with app.run_test(size=(80, 24)) as pilot:
                await self.open_embeddings(screen, pilot)
                before = str(screen.query_one("#embedding-fields", Static).render())
                await pilot.click("#embedding-generate")
                await screen.workers.wait_for_complete()
                self.assertEqual(str(screen.query_one("#embedding-fields", Static).render()), before)
                self.assertIn("Modelo indisponível", str(screen.query_one("#embedding-message", Static).render()))
                self.assertTrue(screen.query_one("#embedding-message", Static).has_class("error"))
                self.assertFalse(screen.query_one("#embedding-generate", Button).disabled)
                self.assertFalse(screen.changed)

    async def test_delete_requires_confirmation_and_preserves_task(self):
        app, screen, service = application()
        service.delete.side_effect = lambda info: setattr(service.info, "return_value", MISSING)
        async with app.run_test(size=(80, 24)) as pilot:
            await self.open_embeddings(screen, pilot)
            await pilot.click("#embedding-delete")
            self.assertIsInstance(app.screen, CatalogConfirm)
            await pilot.press("escape")
            service.delete.assert_not_called()
            await pilot.pause(0.25)
            await pilot.click("#embedding-delete")
            await pilot.click("#catalog-confirm-action")
            service.delete.assert_called_once_with(CURRENT)
            self.assertEqual(screen.details.task, TASK)
            self.assertTrue(screen.query_one("#embedding-delete", Button).disabled)
            self.assertIn("A tarefa foi preservada", str(screen.query_one("#embedding-message", Static).render()))

    async def test_failed_delete_or_metadata_read_reports_error_without_inference(self):
        app, screen, service = application()
        service.delete.side_effect = RuntimeError("O embedding mudou")
        async with app.run_test(size=(80, 24)) as pilot:
            await self.open_embeddings(screen, pilot)
            await pilot.click("#embedding-delete")
            await pilot.click("#catalog-confirm-action")
            self.assertIn("O embedding mudou", str(screen.query_one("#embedding-message", Static).render()))
            self.assertEqual(screen.embedding_info, CURRENT)
            service.info.side_effect = PermissionError("Acesso revogado")
            await pilot.click("#embedding-refresh")
            self.assertIn("Acesso revogado", str(screen.query_one("#embedding-message", Static).render()))
            self.assertTrue(screen.query_one("#embedding-delete", Button).disabled)
            self.assertTrue(screen.query_one("#embedding-generate", Button).disabled)

    async def test_search_still_refreshes_embedding_status(self):
        app, screen, service = application(MISSING)

        async def search(*args):
            service.info.return_value = CURRENT
            return SimilarityResult([SimilarTask(2, "Outra tarefa com título completo", "Pendente", 0.95)], 1, 0)

        with patch("workflowcli.task_details_ui.asyncio.to_thread", side_effect=search):
            async with app.run_test(size=(80, 24)) as pilot:
                await pilot.pause()
                screen.query_one("#task-details-tabs", TabbedContent).active = "task-similar"
                await pilot.pause()
                await pilot.click("#similar-search")
                await screen.workers.wait_for_complete()
                self.assertEqual(screen.embedding_info, CURRENT)
                self.assertFalse(screen.query_one("#similar-search", Button).disabled)
                self.assertIn("1 vetores gerados", str(screen.query_one("#similar-message", Static).render()))
                table = screen.query_one("#similar-table", DataTable)
                self.assertIn("Outra tarefa com título completo", table.render_line(1).text)

    async def test_relationship_tables_have_complete_content_before_hover(self):
        app, screen, service = application()
        other = replace(TASK, id=2, title="Outra tarefa com título completo")
        screen.service.details.return_value = TaskDetails(
            TASK, 1, [TaskComment(1, "Comentário completo", 1, "Ana Souza da Silva", TASK.created_at)],
            [TaskLabel(1, "Refatoração de serviços", "#A7C080")], [], [TaskDependency(2, 1)], [TASK, other],
        )
        async with app.run_test(size=(140, 36)) as pilot:
            await pilot.pause()
            for pane, name, expected in (("task-comments", "comments-table", "Comentário completo"),
                                         ("task-labels", "labels-table", "Refatoração de serviços"),
                                         ("task-dependencies", "dependencies-table", other.title)):
                screen.query_one("#task-details-tabs", TabbedContent).active = pane
                await pilot.pause()
                screen.load_details()
                table = screen.query_one(f"#{name}", DataTable)
                self.assertIn(expected, table.render_line(1).text)
                await pilot.pause()
                before = table.render_line(1).text
                await pilot.hover(table, offset=(3, 1))
                await pilot.pause()
                self.assertEqual(before, table.render_line(1).text)
                await pilot.hover("#task-details-close")
                self.assertEqual(before, table.render_line(1).text)

    async def test_small_terminal_keeps_embedding_actions_and_feedback_visible(self):
        for size in ((100, 36), (80, 24), (60, 20)):
            with self.subTest(size=size):
                app, screen, service = application()
                async with app.run_test(size=size) as pilot:
                    await self.open_embeddings(screen, pilot)
                    for name in ("embedding-generate", "embedding-delete", "embedding-refresh", "embedding-message"):
                        region = screen.query_one(f"#{name}").region
                        self.assertGreater(region.height, 0)
                        self.assertLessEqual(region.bottom, size[1])
                        self.assertLessEqual(region.right, size[0])
