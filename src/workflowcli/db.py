from __future__ import annotations

from contextlib import contextmanager
from collections.abc import Iterator

import psycopg

from .config import DatabaseConfig


@contextmanager
def connection(config: DatabaseConfig) -> Iterator[psycopg.Connection]:
    with psycopg.connect(config.dsn) as conn:
        yield conn
