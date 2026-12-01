"""Run the suite with real PostgreSQL in two newly created disposable databases.

The configured database supplies connection settings only. Application data there
is never modified. The login needs CREATEDB; administrative permission checks may
be skipped when it cannot create a temporary login role.
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from time import monotonic
import unittest
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from workflowcli.config import DatabaseConfig


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Save a credential-free JSON summary.")
    args = parser.parse_args()
    options = conninfo_to_dict(DatabaseConfig.from_environment().dsn)
    options.setdefault("connect_timeout", "5")
    environment = {
        "TEST_DATABASE_URL": "workflowcli_task_check_" + uuid4().hex,
        "TEST_ADMIN_DATABASE_URL": "workflowcli_admin_check_" + uuid4().hex,
    }
    previous = {key: os.environ.get(key) for key in environment}
    created = []
    started = monotonic()
    with psycopg.connect(**options, autocommit=True) as admin:
        try:
            for variable, database in environment.items():
                admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
                created.append(database)
                os.environ[variable] = make_conninfo(**(options | {"dbname": database}))
            tests = Path(__file__).resolve().parents[1] / "tests"
            suite = unittest.defaultTestLoader.discover(str(tests))
            result = unittest.TextTestRunner(verbosity=2).run(suite)
        finally:
            for database in reversed(created):
                admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(database)))
            for key, value in previous.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
    summary = {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "tests_run": result.testsRun,
        "failures": len(result.failures),
        "errors": len(result.errors),
        "skipped": [{"test": test.id(), "reason": reason} for test, reason in result.skipped],
        "successful": result.wasSuccessful(),
        "elapsed_seconds": round(monotonic() - started, 2),
        "disposable_databases_removed": len(created),
        "application_database_modified": False,
    }
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
