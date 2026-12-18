"""T-0b-5: WAL + foreign keys + busy timeout (REL-1 foundation; PERF-1 bound).

Runs core.db's connection setup against a file-backed temp DB — WAL is a
no-op on in-memory DBs (0b Risks table), so the temp DB must be a file.
"""

import sqlite3

from django.conf import settings

from core.db import apply_pragmas


def test_wal_foreign_keys_busy_timeout(tmp_path):
    db_file = tmp_path / "pragmas.sqlite3"
    connection = sqlite3.connect(db_file)
    try:
        apply_pragmas(connection)
        assert connection.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    finally:
        connection.close()

    # The busy timeout bounds DB waits (PERF-1): 10 s, decision 6.
    assert settings.DATABASES["default"]["OPTIONS"]["timeout"] == 10
