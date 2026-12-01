from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values
from psycopg.conninfo import make_conninfo


def find_environment_file(start: Path | None = None) -> Path | None:
    current = (start or Path.cwd()).resolve()
    for directory in (current, *current.parents):
        candidate = directory / ".env"
        if candidate.is_file():
            return candidate
    config_home = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    candidate = config_home / "workflowcli" / ".env"
    if candidate.is_file():
        return candidate
    return None


@dataclass(frozen=True)
class DatabaseConfig:
    dsn: str = field(repr=False)

    @classmethod
    def from_environment(cls) -> DatabaseConfig:
        path = find_environment_file()
        file_values: dict[str, str] = {}
        if path:
            loaded = dotenv_values(path, interpolate=False, encoding="utf-8-sig")
            file_values = {key: value for key, value in loaded.items() if value is not None}
        values = file_values | dict(os.environ)
        if "PGPASSWORD" not in values and values.get("POSTGRES_PASSWORD"):
            values["PGPASSWORD"] = values["POSTGRES_PASSWORD"]
        dsn = values.get("DATABASE_URL")
        if not dsn and all(values.get(key) for key in ("PGHOST", "PGDATABASE", "PGUSER")):
            dsn = ""
            if file_values or ("PGPASSWORD" not in os.environ and values.get("POSTGRES_PASSWORD")):
                names = {"PGHOST": "host", "PGPORT": "port", "PGDATABASE": "dbname",
                         "PGUSER": "user", "PGPASSWORD": "password", "PGSSLMODE": "sslmode",
                         "PGSSLROOTCERT": "sslrootcert", "PGCONNECT_TIMEOUT": "connect_timeout",
                         "PGOPTIONS": "options", "PGPASSFILE": "passfile"}
                dsn = make_conninfo(**{name: values[key] for key, name in names.items() if key in values})
        elif not dsn:
            raise RuntimeError(
                "Defina DATABASE_URL ou PGHOST, PGDATABASE e PGUSER no .env ou no ambiente para o PostgreSQL."
            )
        return cls(dsn=dsn)
