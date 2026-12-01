import json
import tempfile
import unittest
from pathlib import Path

from workflowcli.context import ProjectContext, find_context, write_context


class ContextTests(unittest.TestCase):
    def test_invalid_marker_values_are_rejected(self) -> None:
        invalid = (
            {"project_id": 0, "schema": "projeto"},
            {"project_id": True, "schema": "projeto"},
            {"project_id": "3", "schema": "projeto"},
            {"project_id": 3, "schema": None},
            {"project_id": 3, "schema": "public"},
            {"project_id": 3, "schema": "pg_catalog"},
            {"project_id": 3, "schema": "x, public"},
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            marker = root / ".workflowcli" / "context.json"
            marker.parent.mkdir()
            for data in invalid:
                with self.subTest(data=data):
                    marker.write_text(json.dumps(data))
                    with self.assertRaisesRegex(RuntimeError, "Marcador inválido"):
                        find_context(root)

    def test_existing_context_is_not_overwritten(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            original = ProjectContext(1, "original")
            write_context(root, original)
            with self.assertRaises(RuntimeError):
                write_context(root, ProjectContext(2, "outro"))
            self.assertEqual(find_context(root), (root, original))

    def test_failed_atomic_write_preserves_marker(self) -> None:
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            context = ProjectContext(1, "projeto")
            write_context(root, context)
            with patch.object(Path, "replace", side_effect=OSError("falha")):
                with self.assertRaises(OSError):
                    write_context(root, context)
            self.assertEqual(find_context(root), (root, context))
            self.assertEqual(len(list((root / ".workflowcli").iterdir())), 1)

    def test_context_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            expected = ProjectContext(project_id=7, schema="projeto_teste")

            write_context(root, expected)

            result = find_context(root)

            self.assertEqual(result, (root, expected))

    def test_find_context_walks_to_parent(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            tmp_path = Path(directory)
            root = tmp_path / "project"
            child = root / "src"
            child.mkdir(parents=True)
            marker = root / ".workflowcli" / "context.json"
            marker.parent.mkdir()
            marker.write_text(
                json.dumps({"project_id": 3, "schema": "projeto"})
            )

            self.assertEqual(
                find_context(child),
                (root, ProjectContext(project_id=3, schema="projeto")),
            )
