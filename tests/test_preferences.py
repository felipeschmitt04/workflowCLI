import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from workflowcli.preferences import AppearanceSettings, load_appearance, save_appearance, settings_path


class AppearancePreferencesTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        env = patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.root)})
        env.start()
        self.addCleanup(env.stop)

    def test_missing_preferences_use_default_without_creating_files(self):
        self.assertEqual(load_appearance(), AppearanceSettings())
        self.assertFalse(settings_path().exists())

    def test_selection_and_disabled_state_persist(self):
        expected = AppearanceSettings(animation="matrix", enabled=False, theme="nord")
        save_appearance(expected)
        self.assertEqual(load_appearance(), expected)
        self.assertEqual(settings_path().stat().st_mode & 0o777, 0o600)

    def test_save_preserves_unrelated_preferences(self):
        path = settings_path()
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"other": {"keep": True}, "appearance": {"future": 42}}))
        save_appearance(AppearanceSettings("waves"))
        data = json.loads(path.read_text())
        self.assertEqual(data["other"], {"keep": True})
        self.assertEqual(data["appearance"]["future"], 42)
        self.assertEqual(load_appearance().animation, "waves")

    def test_invalid_settings_are_reported_without_overwriting(self):
        path = settings_path()
        path.parent.mkdir(parents=True)
        for content in ('not-json', '[]', '{"appearance": false}'):
            with self.subTest(content=content):
                path.write_text(content)
                with self.assertRaises(RuntimeError):
                    load_appearance()
                with self.assertRaises(RuntimeError):
                    save_appearance(AppearanceSettings())
                self.assertEqual(path.read_text(), content)

    def test_unknown_effect_and_non_boolean_enabled_are_rejected(self):
        path = settings_path()
        path.parent.mkdir(parents=True)
        for value in ({"animation": "missing"}, {"enabled": "false"}, {"enabled": 0}, {"theme": "missing"}, {"theme": []}):
            with self.subTest(value=value):
                path.write_text(json.dumps({"appearance": value}))
                with self.assertRaises(RuntimeError):
                    load_appearance()

    def test_legacy_animation_preferences_load_with_original_theme(self):
        path = settings_path()
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"appearance": {"animation": "waves", "enabled": False}}))
        self.assertEqual(load_appearance(), AppearanceSettings("waves", False, "workflow"))

    def test_failed_atomic_save_preserves_previous_selection(self):
        original = AppearanceSettings("laser")
        save_appearance(original)
        with patch.object(Path, "replace", side_effect=OSError("sem permissão")):
            with self.assertRaises(OSError):
                save_appearance(AppearanceSettings("matrix"))
        self.assertEqual(load_appearance(), original)
        self.assertEqual(list(settings_path().parent.iterdir()), [settings_path()])

    def test_relative_xdg_config_home_falls_back_to_user_config(self):
        with patch.dict(os.environ, {"XDG_CONFIG_HOME": "relative"}), patch.object(Path, "home", return_value=self.root):
            self.assertEqual(settings_path(), self.root / ".config" / "workflowcli" / "settings.json")
