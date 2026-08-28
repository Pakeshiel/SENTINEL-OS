from sentinel.storage.database import connect, database_path, initialize


def test_database_path():
    path = database_path()

    assert path.name == "sentinel.db"
    assert path.parent.name == ".sentinel"


def test_initialize_creates_metadata():
    initialize()

    with connect() as connection:
        row = connection.execute(
            """
            SELECT value
            FROM system_metadata
            WHERE key = 'schema_version'
            """
        ).fetchone()

    assert row is not None
    assert row["value"] == "1"


def test_database_is_sqlite():
    initialize()

    with connect() as connection:
        row = connection.execute(
            "PRAGMA database_list"
        ).fetchone()

    assert row is not None
