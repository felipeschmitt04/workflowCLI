import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from textual.widgets import Button, Select, Switch, TabbedContent

from workflowcli.animations import ANIMATION_OPTIONS, EffectRenderer
from workflowcli.context import ProjectContext
from workflowcli.preferences import AppearanceSettings, load_appearance, save_appearance, settings_path
from workflowcli.settings_ui import AnimationPreview, AppearancePanel, SettingsApp
from workflowcli.splash import LogoSplash
from workflowcli.tui import TaskApp
from workflowcli.themes import THEME_OPTIONS


class SettingsUiTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        env = patch.dict(os.environ, {"XDG_CONFIG_HOME": temporary.name})
        env.start()
        self.addCleanup(env.stop)

    async def test_select_effect_disable_save_and_reopen(self):
        app = SettingsApp()
        async with app.run_test(size=(100, 36)) as pilot:
            app.query_one("#animation-effect", Select).value = "matrix"
            app.query_one("#animation-enabled", Switch).value = False
            await pilot.pause()
            await pilot.click("#appearance-save")
            self.assertEqual(load_appearance(), AppearanceSettings("matrix", False))
        reopened = SettingsApp()
        async with reopened.run_test(size=(100, 36)) as pilot:
            await pilot.pause()
            self.assertEqual(reopened.query_one("#animation-effect", Select).value, "matrix")
            self.assertFalse(reopened.query_one("#animation-enabled", Switch).value)

    async def test_theme_previews_reset_save_and_reopen(self):
        app = SettingsApp()
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            original = app.screen.styles.background
            for _, theme in THEME_OPTIONS:
                app.query_one("#appearance-theme", Select).value = theme
                await pilot.pause()
                self.assertEqual(app.theme, theme)
            self.assertNotEqual(app.screen.styles.background, original)
            self.assertEqual(load_appearance().theme, "workflow")
            await pilot.click("#appearance-reset")
            await pilot.pause()
            self.assertEqual(app.theme, "workflow")
            self.assertEqual(app.screen.styles.background, original)
            app.query_one("#appearance-theme", Select).value = "nord"
            await pilot.pause()
            await pilot.click("#appearance-save")
            self.assertEqual(load_appearance().theme, "nord")
        reopened = SettingsApp()
        async with reopened.run_test(size=(60, 20)) as pilot:
            await pilot.pause()
            self.assertEqual(reopened.theme, "nord")
            self.assertEqual(reopened.query_one("#appearance-theme", Select).value, "nord")
            self.assertLessEqual(reopened.query_one("#appearance-save", Button).region.bottom, 20)

    async def test_preview_uses_selection_without_saving_and_ignores_disable_override(self):
        save_appearance(AppearanceSettings("snakes", False))
        app = SettingsApp()
        with patch.dict(os.environ, {"WORKFLOWCLI_NO_ANIMATION": "1"}):
            async with app.run_test(size=(100, 36)) as pilot:
                app.query_one("#animation-effect", Select).value = "waves"
                await pilot.pause()
                await pilot.click("#animation-preview")
                self.assertIsInstance(app.screen, AnimationPreview)
                splash = app.screen.query_one(LogoSplash)
                self.assertIsInstance(splash.renderer, EffectRenderer)
                self.assertEqual(splash.renderer.effect, "waves")
                self.assertFalse(splash.finished)
                await pilot.press("q")
                self.assertEqual(len(app.screen_stack), 1)
                self.assertTrue(splash.finished)
                self.assertEqual(app.query_one("#animation-effect", Select).value, "waves")
                self.assertEqual(load_appearance(), AppearanceSettings("snakes", False))

    async def test_preview_finishes_and_returns_to_settings_once(self):
        app = SettingsApp()
        async with app.run_test(size=(100, 36)) as pilot:
            await pilot.pause()
            self.assertTrue(await pilot.click("#animation-preview"))
            await pilot.pause()
            preview = app.screen
            splash = preview.query_one(LogoSplash)
            splash.started_at -= splash.renderer.duration + 1
            splash.render_frame()
            await pilot.pause()
            self.assertEqual(len(app.screen_stack), 1)
            self.assertTrue(preview.closed)
            self.assertFalse(settings_path().exists())

    async def test_reset_discards_unsaved_changes(self):
        save_appearance(AppearanceSettings("laser"))
        app = SettingsApp()
        async with app.run_test(size=(100, 36)) as pilot:
            app.query_one("#animation-effect", Select).value = "grid"
            app.query_one("#animation-enabled", Switch).value = False
            await pilot.pause()
            await pilot.click("#appearance-reset")
            self.assertEqual(app.query_one("#animation-effect", Select).value, "laser")
            self.assertTrue(app.query_one("#animation-enabled", Switch).value)
            self.assertEqual(load_appearance(), AppearanceSettings("laser"))

    async def test_failed_save_keeps_form_and_existing_preferences(self):
        save_appearance(AppearanceSettings("laser"))
        app = SettingsApp()
        async with app.run_test(size=(100, 36)) as pilot:
            app.query_one("#animation-effect", Select).value = "grid"
            await pilot.pause()
            with patch("workflowcli.settings_ui.save_appearance", side_effect=OSError("sem permissão")):
                await pilot.click("#appearance-save")
            self.assertEqual(app.query_one("#animation-effect", Select).value, "grid")
            self.assertTrue(app.query_one("#appearance-message").has_class("error"))
            self.assertEqual(load_appearance(), AppearanceSettings("laser"))

    async def test_settings_tab_does_not_activate_task_shortcuts_or_reload_tasks(self):
        app = TaskApp(MagicMock(), ProjectContext(1, "teste"))
        app.service = MagicMock()
        app.service.list_tasks.return_value = []
        async with app.run_test(size=(100, 36)) as pilot:
            await pilot.press("f2")
            self.assertEqual(app.query_one(TabbedContent).active, "settings-tab")
            app.query_one("#animation-effect", Select).value = "orbits"
            app.query_one("#animation-enabled", Switch).focus()
            await pilot.press("n", "d", "e", "ctrl+r")
            self.assertEqual(len(app.screen_stack), 1)
            app.service.task_choices.assert_not_called()
            self.assertEqual(app.service.list_tasks.call_count, 1)
            await pilot.press("ctrl+s")
            self.assertEqual(load_appearance().animation, "orbits")
            await pilot.press("f1")
            self.assertEqual(app.query_one(TabbedContent).active, "tasks-tab")

    async def test_all_eight_choices_are_available_and_small_terminal_can_save(self):
        app = SettingsApp()
        async with app.run_test(size=(60, 20)) as pilot:
            panel = app.query_one(AppearancePanel)
            self.assertTrue(panel.has_class("compact"))
            for effect in ANIMATION_OPTIONS:
                app.query_one("#animation-effect", Select).value = effect.id
                await pilot.pause()
            app.query_one("#animation-enabled", Switch).value = False
            app.query_one("#animation-enabled", Switch).focus()
            await pilot.press("ctrl+s")
            self.assertEqual(load_appearance(), AppearanceSettings("grid", False))
