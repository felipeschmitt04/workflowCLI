from datetime import datetime, timezone
import unittest
from unittest.mock import MagicMock

from rich.cells import cell_len
from rich.text import Text
from textual.app import App, ComposeResult
from textual.widgets import Button, DataTable, Input, Select, Static

from workflowcli.catalog_ui import CatalogEditor, CatalogPanel
from workflowcli.models.catalog import CATALOGS
from workflowcli.models.report import REPORTS, ReportResult, ReportRow
from workflowcli.reports_ui import ReportsPanel
from workflowcli.team_ui import TeamPanel
from workflowcli.ui import BASE_CSS, configure_theme, set_table_columns


MEMBER = (1, "Ana Souza da Silva", "ana.souza@example.invalid", "desenvolvedor")


class PanelApp(App):
    CSS = BASE_CSS

    def __init__(self, panel):
        super().__init__()
        configure_theme(self)
        self.panel = panel

    def compose(self) -> ComposeResult:
        yield self.panel
        yield Button("Mover foco", id="focus-target")


class RenderingTests(unittest.IsolatedAsyncioTestCase):
    async def test_label_catalog_and_editor_show_color_swatches(self):
        service = MagicMock()
        service.list_records.return_value = []
        panel = CatalogPanel(service)
        app = PanelApp(panel)
        async with app.run_test(size=(100, 36)) as pilot:
            service.list_records.return_value = [{"id_label": 1, "nome": "Backend", "cor": "#FF8800"}]
            panel.query_one("#catalog-kind", Select).value = "label"
            await pilot.pause()
            table = panel.query_one(DataTable)
            name, color = table.get_row_at(0)[1:]
            self.assertEqual(name.plain, "■ Backend")
            self.assertEqual(color.get_style_at_offset(app.console, 0).color.name, "#ff8800")
            self.assertEqual(table.cursor_foreground_priority, "renderable")
            app.push_screen(CatalogEditor(service, CATALOGS["label"]))
            await pilot.pause()
            app.screen.query_one("#catalog-field-cor", Input).value = "#00AABB"
            await pilot.pause()
            preview = app.screen.query_one("#catalog-color-preview", Static).render()
            self.assertEqual(preview.get_style_at_offset(0).foreground.hex, "#00AABB")
            app.screen.query_one("#catalog-field-cor", Input).value = "inválida"
            await pilot.pause()
            preview = app.screen.query_one("#catalog-color-preview", Static).render()
            self.assertIsNone(preview.get_style_at_offset(0).foreground)

    async def assert_stable_row(self, table, reload, pilot, expected):
        reload()
        immediate = table.render_line(1).text
        for value in expected:
            self.assertIn(value, immediate)
        await pilot.pause()
        before = table.render_line(1).text
        await pilot.hover(table, offset=(3, 1))
        await pilot.pause()
        self.assertEqual(before, table.render_line(1).text)
        await pilot.hover("#focus-target")
        await pilot.pause()
        self.assertEqual(before, table.render_line(1).text)

    async def test_members_and_global_participants_do_not_need_hover_to_reveal_content(self):
        service = MagicMock()
        service.list_project_members.return_value = [MEMBER]
        service.list_catalog.return_value = [(*MEMBER[:3], "ana_souza")]
        panel = TeamPanel(service)
        async with PanelApp(panel).run_test(size=(120, 36)) as pilot:
            await pilot.pause()
            table = panel.query_one(DataTable)
            await self.assert_stable_row(table, panel.load_members, pilot, MEMBER[1:])
            panel.query_one("#team-scope", Select).value = "catalog"
            await pilot.pause()
            await self.assert_stable_row(table, panel.load_members, pilot, (*MEMBER[1:3], "ana_souza"))

    async def test_catalog_and_reports_use_complete_widths_on_first_render(self):
        catalog = MagicMock()
        catalog.list_records.return_value = [{"id_categoria": 1, "nome": "Desenvolvimento de serviços", "descricao": "Descrição com acentuação e 界"}]
        panel = CatalogPanel(catalog)
        async with PanelApp(panel).run_test(size=(140, 36)) as pilot:
            await pilot.pause()
            await self.assert_stable_row(panel.query_one(DataTable), panel.load_records, pilot,
                                         ("Desenvolvimento de serviços", "Descrição com acentuação e 界"))
        reports = MagicMock()
        reports.run.return_value = ReportResult(REPORTS["completed"], [ReportRow((MEMBER[1],), 123)], datetime.now(timezone.utc))
        panel = ReportsPanel(reports)
        async with PanelApp(panel).run_test(size=(160, 40)) as pilot:
            await pilot.pause()
            await self.assert_stable_row(panel.query_one(DataTable), panel.load_report, pilot, (MEMBER[1], "123"))

    async def test_button_background_does_not_change_with_focus_hover_or_press(self):
        service = MagicMock()
        service.list_project_members.return_value = [MEMBER]
        app = PanelApp(TeamPanel(service))
        async with app.run_test(size=(120, 36)) as pilot:
            await pilot.pause()
            for name in ("team-refresh", "team-create", "team-delete"):
                button = app.query_one(f"#{name}", Button)
                app.query_one("#focus-target").focus()
                await pilot.hover("#focus-target")
                await pilot.pause()
                background = button.styles.background
                await pilot.hover(button)
                await pilot.pause()
                self.assertFalse(button.styles.text_style.underline)
                self.assertEqual(button.styles.background, background)
                button.focus()
                await pilot.pause()
                self.assertEqual(button.styles.background, background)
                self.assertEqual(button.styles.background_tint.a, 0)
                self.assertFalse(button.styles.text_style.underline)
                self.assertTrue(button.styles.text_style.bold)
                await pilot.hover(button)
                button.add_class("-active")
                await pilot.pause()
                self.assertEqual(button.styles.background, background)
                self.assertEqual(button.styles.tint.a, 0)
                self.assertEqual(button.styles.background_tint.a, 0)
                self.assertFalse(button.styles.text_style.underline)
                button.remove_class("-active")

    async def test_table_surface_header_and_selection_stay_consistent_when_focus_changes(self):
        service = MagicMock()
        service.list_project_members.return_value = [MEMBER]
        app = PanelApp(TeamPanel(service))
        async with app.run_test(size=(120, 36)) as pilot:
            await pilot.pause()
            table = app.query_one(DataTable)
            app.query_one("#focus-target").focus()
            await pilot.pause()
            components = ("datatable--header", "datatable--cursor")
            before = [table.get_component_styles(name).rich_style for name in components]
            background = table.styles.background
            table.focus()
            await pilot.pause()
            self.assertEqual(table.styles.background, background)
            self.assertEqual(table.styles.background_tint.a, 0)
            self.assertEqual([table.get_component_styles(name).rich_style for name in components], before)

    async def test_long_and_wide_unicode_content_uses_horizontal_scroll_without_resizing_columns(self):
        table = DataTable(id="wide-table")
        table.styles.height = "1fr"
        app = PanelApp(table)
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            value = Text("Álvaro 界 " * 12)
            set_table_columns(table, ("Nome",), [(value,)])
            table.add_row(value)
            width = table.ordered_columns[0].width
            self.assertEqual(width, cell_len(value.plain))
            await pilot.pause()
            await pilot.resize_terminal(60, 20)
            await pilot.pause()
            self.assertEqual(table.ordered_columns[0].width, width)
            self.assertEqual(table.get_row_at(0), [value])
            self.assertGreater(table.max_scroll_x, 0)
