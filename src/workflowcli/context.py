from __future__ import annotations

import json
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path


MARKER_DIRECTORY = ".workflowcli"
MARKER_FILENAME = "context.json"


@dataclass(frozen=True)
class ProjectContext:
    project_id: int
    schema: str

    def __post_init__(self) -> None:
        if type(self.project_id) is not int or self.project_id <= 0:
            raise ValueError("ID de projeto inválido.")
        validate_schema(self.schema)


def validate_schema(schema: str) -> None:
    if (
        not isinstance(schema, str)
        or not re.fullmatch(r"[a-z][a-z0-9_]{0,62}", schema)
        or schema in {"public", "information_schema"}
        or schema.startswith("pg_")
    ):
        raise ValueError("Schema inválido. Use letras minúsculas, números e underscore.")


def marker_path(root: Path) -> Path:
    return root / MARKER_DIRECTORY / MARKER_FILENAME


def write_context(root: Path, context: ProjectContext, *, replace_existing: bool = False) -> None:
    path = marker_path(root)
    path.parent.mkdir(mode=0o700, exist_ok=True)
    if path.exists() and not replace_existing:
        existing = find_context(root)
        if existing != (root.resolve(), context):
            raise RuntimeError("A pasta já está associada a outro projeto.")
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False,
        ) as file:
            temporary = Path(file.name)
            json.dump(
                {"project_id": context.project_id, "schema": context.schema},
                file, indent=2,
            )
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def find_context(start: Path) -> tuple[Path, ProjectContext] | None:
    current = start.resolve()
    for directory in (current, *current.parents):
        path = marker_path(directory)
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text())
            context = ProjectContext(
                project_id=data["project_id"],
                schema=data["schema"],
            )
        except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"Marcador inválido: {path}") from exc
        return directory, context
    return None
