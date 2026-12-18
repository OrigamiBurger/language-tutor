"""SQLite durability substrate (REL-1 foundation; decision 6).

journal_mode=WAL + synchronous=NORMAL + foreign_keys=ON per connection, via
the connection_created signal (wired in core/apps.py, sqlite3 vendor only);
the busy timeout lives in DATABASES["default"]["OPTIONS"]["timeout"] (base.py).
10 s bounds writer contention for a single-user app — PERF-1: no endpoint
blocks the UI indefinitely.
"""


def apply_pragmas(connection) -> None:
    """Apply the durability pragmas to a SQLite connection.

    Takes any DB-API-style connection (T-0b-5 calls this directly against a
    file-backed temp DB; raw sqlite3 cursors lack the context-manager
    protocol, so no `with`).
    """
    cursor = connection.cursor()
    try:
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA synchronous=NORMAL;")
        cursor.execute("PRAGMA foreign_keys=ON;")
    finally:
        cursor.close()


def configure_connection(sender, connection, **kwargs) -> None:
    if connection.vendor == "sqlite":
        apply_pragmas(connection)
