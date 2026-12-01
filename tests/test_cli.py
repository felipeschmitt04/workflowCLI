import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from workflowcli.cli import init_project, main, open_project, recover_project, run_startup_animation
from workflowcli.context import ProjectContext, find_context
from workflowcli.init_wizard import InitData
from workflowcli.preferences import AppearanceSettings
from workflowcli.services.initialization_service import InitializationResult


class CliTests(unittest.TestCase):
    def setUp(self):
        startup = patch("workflowcli.cli.run_startup_animation")
        self.startup = startup.start()
        self.addCleanup(startup.stop)
        preferences = patch("workflowcli.cli.load_appearance", return_value=AppearanceSettings())
        self.preferences = preferences.start()
        self.addCleanup(preferences.stop)

    def test_only_tui_commands_show_startup(self):
        cases = (
            ([], "open_project", True),
            (["projects"], "show_projects", False),
            (["embeddings-prepare"], "prepare_embeddings", False),
            (["embeddings-prepare", "--offline"], "prepare_embeddings", False),
            (["."], "open_project", True),
            (["open"], "open_project", True),
            (["init"], "init_with_wizard", True),
            (["db-check"], "check_database", False),
            (["admin"], "administer", True),
            (["db-setup", "--demo"], "administer", False),
            (["db-seed", "--demo"], "administer", False),
            (["db-drop", "--confirm", "EXCLUIR teste"], "administer", False),
            (["recover"], "recover_project", False),
            (["settings"], "open_settings", True),
            (["init", "Projeto", "projeto", "--participant-name", "Nome", "--participant-email", "n@example.com", "--participant-username", "nome"], "init_project", False),
        )
        for argv, target, expects_animation in cases:
            events = []
            expected_events = (
                ["intro", "command"]
                if expects_animation
                else ["command"]
            )
            with self.subTest(argv=argv), patch("sys.argv", ["workflowcli", *argv]), patch("workflowcli.cli.run_startup_animation", side_effect=lambda: events.append("intro")) as startup, patch(f"workflowcli.cli.{target}", side_effect=lambda *args, **kwargs: events.append("command")) as command:
                main()
                self.assertEqual(events, expected_events)
                if expects_animation:
                    startup.assert_called_once_with()
                else:
                    startup.assert_not_called()
                if target == "init_with_wizard":
                    self.assertFalse(
                        command.call_args.kwargs["show_splash"]
                    )

    def test_startup_runs_on_interactive_terminal(self):
        with patch.dict(os.environ, {"WORKFLOWCLI_NO_ANIMATION": "0"}), patch("sys.stdin.isatty", return_value=True), patch("sys.stdout.isatty", return_value=True), patch("workflowcli.cli.SplashApp") as splash:
            run_startup_animation()
            splash.return_value.run.assert_called_once_with()

    def test_startup_uses_saved_effect(self):
        self.preferences.return_value = AppearanceSettings("waves")
        with patch.dict(os.environ, {"WORKFLOWCLI_NO_ANIMATION": "0"}), patch("sys.stdin.isatty", return_value=True), patch("sys.stdout.isatty", return_value=True), patch("workflowcli.cli.SplashApp") as splash:
            run_startup_animation()
            splash.assert_called_once_with(animation="waves")

    def test_saved_disabled_setting_skips_startup(self):
        self.preferences.return_value = AppearanceSettings("matrix", enabled=False)
        with patch.dict(os.environ, {"WORKFLOWCLI_NO_ANIMATION": "0"}), patch("sys.stdin.isatty", return_value=True), patch("sys.stdout.isatty", return_value=True), patch("workflowcli.cli.SplashApp") as splash:
            run_startup_animation()
            splash.assert_not_called()

    def test_corrupt_preferences_do_not_block_command(self):
        self.preferences.side_effect = RuntimeError("Configurações inválidas")
        with patch.dict(os.environ, {"WORKFLOWCLI_NO_ANIMATION": "0"}), patch("sys.stdin.isatty", return_value=True), patch("sys.stdout.isatty", return_value=True), patch("workflowcli.cli.SplashApp") as splash, patch("sys.stderr", new_callable=io.StringIO) as error:
            run_startup_animation()
            splash.assert_not_called()
            self.assertIn("workflowcli settings", error.getvalue())

    def test_settings_does_not_require_project_or_database(self):
        with patch("sys.argv", ["workflowcli", "settings"]), patch("workflowcli.cli.SettingsApp") as settings, patch("workflowcli.cli.DatabaseConfig.from_environment") as database, patch("workflowcli.cli.find_context") as context:
            main()
            settings.return_value.run.assert_called_once_with()
            database.assert_not_called()
            context.assert_not_called()

    def test_startup_skips_redirected_input_or_output(self):
        for stdin, stdout in ((False, True), (True, False), (False, False)):
            with self.subTest(stdin=stdin, stdout=stdout), patch.dict(os.environ, {"WORKFLOWCLI_NO_ANIMATION": "0"}), patch("sys.stdin.isatty", return_value=stdin), patch("sys.stdout.isatty", return_value=stdout), patch("workflowcli.cli.SplashApp") as splash:
                run_startup_animation()
                splash.assert_not_called()

    def test_animation_can_be_disabled(self):
        with patch.dict(os.environ, {"WORKFLOWCLI_NO_ANIMATION": "1"}), patch("sys.stdin.isatty", return_value=True), patch("sys.stdout.isatty", return_value=True), patch("workflowcli.cli.SplashApp") as splash:
            run_startup_animation()
            splash.assert_not_called()

    def test_help_does_not_open_splash(self):
        with patch("sys.argv", ["workflowcli", "--help"]), patch("sys.stdout", new_callable=io.StringIO):
            with self.assertRaises(SystemExit) as error:
                main()
            self.assertEqual(error.exception.code, 0)
            self.startup.assert_not_called()

    def test_open_checks_access_before_starting_tui(self):
        context = ProjectContext(1, "projeto")
        with patch("workflowcli.cli.find_context", return_value=(Path.cwd(), context)), patch("workflowcli.cli.DatabaseConfig.from_environment") as config, patch("workflowcli.cli.psycopg.connect") as connect, patch("workflowcli.cli.AdminRepository") as admin, patch("workflowcli.cli.ProjectService") as projects, patch("workflowcli.cli.TaskApp") as app:
            admin.return_value.catalog_exists.return_value = True
            projects.return_value.find.side_effect = PermissionError("negado")
            with self.assertRaises(PermissionError):
                open_project()
            connect.assert_called_once_with(config.return_value.dsn, autocommit=True)
            app.assert_not_called()

    def test_recovery_checks_access_before_writing_marker(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            conn = MagicMock()
            with patch("workflowcli.cli.DatabaseConfig.from_environment"), patch("workflowcli.cli.connection") as connection, patch("workflowcli.cli.InitializationService") as initialization:
                connection.return_value.__enter__.return_value = conn
                initialization.return_value.recover_project.side_effect = PermissionError("negado")
                with self.assertRaises(PermissionError):
                    recover_project(root)
            self.assertIsNone(find_context(root))

    def test_default_and_dot_open_project(self):
        for argv in (["workflowcli"], ["workflowcli", "."]):
            with self.subTest(argv=argv), patch("sys.argv", argv), patch("workflowcli.cli.open_project") as open_project:
                main()
                open_project.assert_called_once_with(Path.cwd())

    def test_init_passes_root_to_wizard(self):
        with patch("sys.argv", ["workflowcli", "init", "--root", "/tmp/project"]), patch("workflowcli.cli.InitWizard") as wizard:
            wizard.return_value.run.return_value = None
            main()
            wizard.assert_called_once_with(Path("/tmp/project"), show_splash=False)

    def test_explicit_init(self):
        argv = ["workflowcli", "init", "Projeto", "projeto", "--participant-name", "Nome", "--participant-email", "n@example.com", "--participant-username", "nome"]
        with patch("sys.argv", argv), patch("workflowcli.cli.init_project") as create:
            main()
            create.assert_called_once_with(InitData("Projeto", "projeto", "Nome", "n@example.com", "nome", "gestor", Path.cwd()))

    def test_explicit_init_accepts_project_description(self):
        argv = ["workflowcli", "init", "Projeto", "projeto", "--participant-name", "Nome", "--participant-email", "n@example.com", "--participant-username", "nome", "--description", "Descrição do projeto"]
        with patch("sys.argv", argv), patch("workflowcli.cli.init_project") as create:
            main()
            self.assertEqual(create.call_args.args[0].project_description, "Descrição do projeto")
            self.startup.assert_not_called()

    def test_description_can_prefill_interactive_wizard(self):
        with patch("sys.argv", ["workflowcli", "init", "--description", "Descrição inicial"]), patch("workflowcli.cli.InitWizard") as wizard:
            wizard.return_value.run.return_value = None
            main()
            wizard.assert_called_once_with(Path.cwd(), show_splash=False, description="Descrição inicial")

    def test_init_normalizes_description_in_initialization_service(self):
        for description in (None, " \n ", "  Descrição com 'aspas'\ne outra linha.  "):
            with self.subTest(description=description), tempfile.TemporaryDirectory() as directory:
                data = InitData("Projeto", "projeto", "Nome", "n@example.com", "nome", "gestor", Path(directory), description)
                conn = MagicMock()
                result = InitializationResult(ProjectContext(11, "projeto"), "Projeto", False)
                with patch("workflowcli.cli.DatabaseConfig.from_environment"), patch("workflowcli.cli.connection") as connection, patch("workflowcli.cli.InitializationService") as initialization:
                    connection.return_value.__enter__.return_value = conn
                    initialization.return_value.create_project.return_value = result
                    init_project(data)
                self.assertEqual(initialization.return_value.create_project.call_args.kwargs["description"], description)

    def test_partial_explicit_init_is_rejected(self):
        with patch("sys.argv", ["workflowcli", "init", "Projeto"]), patch("workflowcli.cli.init_project") as create, patch("sys.stderr", new_callable=io.StringIO):
            with self.assertRaises(SystemExit) as error:
                main()
            self.assertEqual(error.exception.code, 2)
            create.assert_not_called()

    def test_marker_failure_can_be_recovered_without_creating_another_project(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            conn = MagicMock()
            data = InitData("Projeto", "projeto", "Nome", "n@example.com", "nome", "gestor", root)
            result = InitializationResult(ProjectContext(11, "projeto"), "Projeto", False)
            with patch("workflowcli.cli.DatabaseConfig.from_environment"), patch("workflowcli.cli.connection") as connection, patch("workflowcli.cli.InitializationService") as initialization:
                connection.return_value.__enter__.return_value = conn
                initialization.return_value.create_project.return_value = result
                initialization.return_value.recover_project.return_value = result
                with patch("workflowcli.cli.write_context", side_effect=OSError("sem permissão")):
                    with self.assertRaisesRegex(RuntimeError, "workflowcli recover"):
                        init_project(data)
                # Connection context exited successfully before marker failure.
                connection.return_value.__exit__.assert_called_once_with(None, None, None)
                recover_project(root)
                self.assertEqual(find_context(root), (root, ProjectContext(11, "projeto")))

    def test_init_cannot_overwrite_another_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            data = InitData("Projeto", "projeto", "Nome", "n@example.com", "nome", "gestor", Path(directory))
            conn = MagicMock()
            with patch("workflowcli.cli.DatabaseConfig.from_environment"), patch("workflowcli.cli.connection") as connection, patch("workflowcli.cli.InitializationService") as initialization:
                connection.return_value.__enter__.return_value = conn
                initialization.return_value.create_project.side_effect = PermissionError("identidade incompatível")
                with self.assertRaises(PermissionError):
                    init_project(data)
                self.assertIsNone(find_context(data.root))
