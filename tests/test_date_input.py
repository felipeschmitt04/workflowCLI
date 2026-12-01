from datetime import date, datetime, timezone
import unittest
from unittest.mock import MagicMock

from textual import events
from textual.app import App, ComposeResult
from textual.widgets import Button, Input

from workflowcli.date_input import DateInput
from workflowcli.dates import parse_date
from workflowcli.catalog_ui import CatalogEditor
from workflowcli.models.catalog import CATALOGS
from workflowcli.models.report import REPORTS, ReportResult
from workflowcli.reports_ui import ReportsPanel
from workflowcli.services.catalog_service import CatalogService


class DateApp(App):
    def compose(self) -> ComposeResult:
        yield DateInput(id="optional")
        yield DateInput("31/12/2026", id="existing")
        yield DateInput("01/11/2026", required=True, id="required")


class DateInputTests(unittest.IsolatedAsyncioTestCase):
    async def test_typing_inserts_slashes_and_rejects_letters_and_excess_digits(self):
        app = DateApp()
        async with app.run_test() as pilot:
            field = app.query_one("#optional", DateInput)
            field.focus()
            await pilot.press("3", "1", "a", "-", "1", "2", "2", "0", "2", "6", "9")
            self.assertEqual(field.value, "31/12/2026")
            self.assertEqual(parse_date(field.value), date(2026, 12, 31))

    async def test_pasting_digits_or_formatted_date_and_rejecting_other_formats(self):
        app = DateApp()
        async with app.run_test() as pilot:
            field = app.query_one("#existing", DateInput)
            field.focus()
            for pasted in ("01022027", "29/02/2028"):
                field.select_all()
                field.post_message(events.Paste(pasted))
                await pilot.pause()
                self.assertEqual(field.value, "01/02/2027" if pasted == "01022027" else pasted)
            for pasted in ("2027-02-01", "não é uma data", "0102202711"):
                before = field.value
                field.select_all()
                field.post_message(events.Paste(pasted))
                await pilot.pause()
                self.assertEqual(field.value, before)

    async def test_selection_replaces_digit_slots_and_can_clear_optional_date(self):
        app = DateApp()
        async with app.run_test() as pilot:
            field = app.query_one("#existing", DateInput)
            field.focus()
            await pilot.press("home", "shift+right", "shift+right", "0", "1")
            self.assertEqual(field.value, "01/12/2026")
            await pilot.press("end", "shift+home", "backspace")
            self.assertEqual(field.value, "")
            self.assertIsNone(parse_date(field.value))
            await pilot.press("2", "9", "0", "2", "2", "0", "2", "8", "backspace", "9")
            self.assertEqual(field.value, "29/02/2029")
            self.assertFalse(field.validate(field.value).is_valid)

    async def test_deleting_in_middle_preserves_other_date_parts_and_separators(self):
        app = DateApp()
        async with app.run_test() as pilot:
            field = app.query_one("#existing", DateInput)
            field.focus()
            await pilot.press("home", "right", "right", "delete")
            self.assertEqual(field.value, "31/ 2/2026")
            await pilot.press("0")
            self.assertEqual(field.value, "31/02/2026")
            self.assertFalse(field.validate(field.value).is_valid)
            field.select_all()
            await pilot.press("delete")
            self.assertEqual(field.value, "")

    async def test_calendar_validation_distinguishes_blank_optional_required_and_partial(self):
        app = DateApp()
        async with app.run_test():
            optional = app.query_one("#optional", DateInput)
            required = app.query_one("#required", DateInput)
            self.assertTrue(optional.is_valid)
            required.clear()
            self.assertFalse(required.validate(required.value).is_valid)
            for text in ("31/02/2026", "29/02/2027", "00/12/2026", "12/13/2026", "12/", "12/12/0000"):
                optional.value = text
                self.assertFalse(optional.validate(text).is_valid, text)
            optional.value = "29/02/2028"
            self.assertTrue(optional.validate(optional.value).is_valid)

    async def test_checkpoint_masks_save_dates_and_keep_interval_validation(self):
        app = DateApp()
        service = MagicMock()
        service.normalize.side_effect = CatalogService.normalize
        async with app.run_test(size=(100, 36)) as pilot:
            app.push_screen(CatalogEditor(service, CATALOGS["checkpoint"]))
            await pilot.pause()
            app.screen.query_one("#catalog-field-nome", Input).value = "Entrega"
            start = app.screen.query_one("#catalog-field-data_inicio", DateInput)
            end = app.screen.query_one("#catalog-field-data_fim", DateInput)
            start.focus()
            await pilot.press(*"20112026")
            end.focus()
            await pilot.press(*"19112026")
            app.screen.query_one("#catalog-save", Button).press()
            await pilot.pause()
            service.save.assert_not_called()
            end.focus()
            end.select_all()
            end.post_message(events.Paste("22112026"))
            await pilot.pause()
            app.screen.query_one("#catalog-save", Button).press()
            await pilot.pause()
            self.assertEqual(service.save.call_args.args[1]["data_inicio"], date(2026, 11, 20))
            self.assertEqual(service.save.call_args.args[1]["data_fim"], date(2026, 11, 22))

    async def test_report_masks_reject_incomplete_dates_before_querying(self):
        service = MagicMock()
        service.run.return_value = ReportResult(REPORTS["completed"], [], datetime.now(timezone.utc))

        class ReportApp(App):
            def compose(self):
                yield ReportsPanel(service)

        app = ReportApp()
        async with app.run_test(size=(100, 36)) as pilot:
            field = app.query_one("#report-start", DateInput)
            service.reset_mock()
            field.clear()
            field.focus()
            await pilot.press("0", "1")
            app.query_one("#report-refresh", Button).press()
            await pilot.pause()
            service.run.assert_not_called()
            field.select_all()
            field.post_message(events.Paste("01112026"))
            await pilot.pause()
            app.query_one("#report-end", DateInput).value = "30/11/2026"
            app.query_one("#report-refresh", Button).press()
            await pilot.pause()
            service.run.assert_called_once_with("completed", date(2026, 11, 1), date(2026, 11, 30))
