import unittest
from unittest.mock import MagicMock

from workflowcli.access import validate_access
from workflowcli.context import ProjectContext


class AccessTests(unittest.TestCase):
    def test_missing_membership_denies_access(self):
        conn = MagicMock()
        conn.cursor.return_value.__enter__.return_value.fetchone.return_value = None
        with self.assertRaises(PermissionError):
            validate_access(conn, ProjectContext(1, "projeto"))

    def test_catalog_validation_uses_authenticated_login(self):
        conn = MagicMock()
        cursor = conn.cursor.return_value.__enter__.return_value
        cursor.fetchone.return_value = (1,)
        validate_access(conn, ProjectContext(1, "projeto"))
        query, values = cursor.execute.call_args.args
        self.assertIn("session_user", query)
        self.assertIn("p.ativo", query)
        self.assertEqual(values, (1, "projeto"))
