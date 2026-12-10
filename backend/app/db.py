from sqlalchemy import event
from sqlmodel import Session, SQLModel, create_engine

from .config import DB_PATH

engine = create_engine(f"sqlite:///{DB_PATH}", connect_args={"check_same_thread": False})


@event.listens_for(engine, "connect")
def _sqlite_pragmas(dbapi_conn, _):
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA journal_mode=WAL")
    cur.execute("PRAGMA foreign_keys=ON")
    cur.execute("PRAGMA busy_timeout=5000")
    cur.close()


def init_db() -> None:
    from . import models  # noqa: F401  (register tables)

    SQLModel.metadata.create_all(engine)
    _migrate()
    with engine.begin() as conn:
        # Embedding vectors for semantic search, one row per kb_chunks row (float32 bytes).
        conn.exec_driver_sql(
            "CREATE TABLE IF NOT EXISTS kb_vectors (chunk_rowid INTEGER PRIMARY KEY, kb_id TEXT, source_id TEXT, vec BLOB)"
        )
        conn.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_kb_vectors_kb ON kb_vectors (kb_id)")
        conn.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_kb_vectors_source ON kb_vectors (source_id)")
        # Full-text index over knowledge-base chunks (SQLite FTS5, BM25 ranking).
        conn.exec_driver_sql(
            """
            CREATE VIRTUAL TABLE IF NOT EXISTS kb_chunks USING fts5(
                content,
                kb_id UNINDEXED,
                source_id UNINDEXED,
                source_name UNINDEXED,
                tokenize = 'porter unicode61'
            )
            """
        )


def get_session():
    # expire_on_commit=False: routes return objects after commit; expiring them would drop their fields.
    with Session(engine, expire_on_commit=False) as session:
        yield session


# Columns added after the first release. create_all() never alters existing tables, so add them here.
_ADDED_COLUMNS = {
    "knowledgebase": {"plugin_id": "VARCHAR", "refresh_hours": "INTEGER DEFAULT 0"},
    "knowledgesource": {"options": "JSON DEFAULT '{}'", "synced_at": "DATETIME"},
    "tool": {"plugin_id": "VARCHAR"},
    "skill": {"plugin_id": "VARCHAR"},
    "agent": {"plugin_id": "VARCHAR", "guardrails": "JSON DEFAULT '{}'", "memory": "BOOLEAN DEFAULT 0", "response_schema": "JSON DEFAULT '{}'"},
    "conversation": {"channel": "VARCHAR DEFAULT 'ui'"},
    "plugin": {"format": "VARCHAR DEFAULT 'json'", "root_dir": "VARCHAR DEFAULT ''"},
}


def _migrate() -> None:
    with engine.begin() as conn:
        for table, cols in _ADDED_COLUMNS.items():
            existing = {row[1] for row in conn.exec_driver_sql(f"PRAGMA table_info({table})").fetchall()}
            for col, ddl in cols.items():
                if col not in existing:
                    conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")
                    if col == "plugin_id":
                        conn.exec_driver_sql(f"CREATE INDEX IF NOT EXISTS ix_{table}_{col} ON {table} ({col})")
