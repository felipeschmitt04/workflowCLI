import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from workflowcli.config import DatabaseConfig
from workflowcli.config import find_environment_file
from psycopg.conninfo import conninfo_to_dict


class DatabaseConfigTests(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        patcher = patch("workflowcli.config.find_environment_file", return_value=None)
        self.find = patcher.start()
        self.addCleanup(patcher.stop)

    def test_database_url_takes_precedence(self):
        with patch.dict(os.environ, {"DATABASE_URL": "postgresql://example/test"}, clear=True):
            self.assertEqual(DatabaseConfig.from_environment().dsn, "postgresql://example/test")

    def test_libpq_environment_is_supported(self):
        env = {"PGHOST": "db", "PGDATABASE": "test", "PGUSER": "user", "PGPASSWORD": "a@:/?#b"}
        with patch.dict(os.environ, env, clear=True):
            self.assertEqual(DatabaseConfig.from_environment().dsn, "")

    def test_unconfigured_database_is_rejected(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError):
                DatabaseConfig.from_environment()

    def test_dotenv_loads_compose_password_literally_without_mutating_environment(self):
        path = self.root / ".env"
        path.write_text("PGHOST=127.0.0.1\nPGDATABASE=workflowcli\nPGUSER=workflowcli\n"
                        "POSTGRES_PASSWORD='a$foo${bar}#@:/?\\word'\n")
        self.find.return_value = path
        with patch.dict(os.environ, {}, clear=True):
            config = DatabaseConfig.from_environment()
            values = conninfo_to_dict(config.dsn)
            self.assertEqual(values["password"], "a$foo${bar}#@:/?\\word")
            self.assertEqual(values["host"], "127.0.0.1")
            self.assertNotIn("PGPASSWORD", os.environ)
            self.assertNotIn(values["password"], repr(config))

    def test_exported_values_override_file_and_explicit_password_overrides_alias(self):
        path = self.root / ".env"
        path.write_text("PGHOST=127.0.0.1\nPGDATABASE=workflowcli\nPGUSER=workflowcli\n"
                        "POSTGRES_PASSWORD=file-password\n")
        self.find.return_value = path
        with patch.dict(os.environ, {"PGHOST": "db", "PGPASSWORD": "terminal-password"}, clear=True):
            values = conninfo_to_dict(DatabaseConfig.from_environment().dsn)
            self.assertEqual(values["host"], "db")
            self.assertEqual(values["password"], "terminal-password")

    def test_exported_database_url_overrides_file(self):
        path = self.root / ".env"
        path.write_text("DATABASE_URL=postgresql://file/test\n")
        self.find.return_value = path
        with patch.dict(os.environ, {"DATABASE_URL": "postgresql://terminal/test"}, clear=True):
            self.assertEqual(DatabaseConfig.from_environment().dsn, "postgresql://terminal/test")

    def test_nearest_dotenv_is_used_from_subdirectories(self):
        child = self.root / "project" / "src"
        child.mkdir(parents=True)
        (self.root / ".env").write_text("PGHOST=outer\n")
        nearest = self.root / "project" / ".env"
        nearest.write_text("PGHOST=inner\n")
        self.assertEqual(find_environment_file(child), nearest)

    def test_global_config_is_fallback_when_directory_tree_has_no_dotenv(self):
        config_home = self.root / "config"
        global_file = config_home / "workflowcli" / ".env"
        global_file.parent.mkdir(parents=True)
        global_file.write_text("DATABASE_URL=postgresql://global/test\n")
        working = self.root / "unrelated" / "child"
        working.mkdir(parents=True)
        with patch.dict(os.environ, {"XDG_CONFIG_HOME": str(config_home)}, clear=True):
            self.assertEqual(find_environment_file(working), global_file)
