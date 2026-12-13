from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from .config import get_settings

settings = get_settings()

_is_sqlite = settings.database_url.startswith("sqlite")
_connect_args = {"check_same_thread": False, "timeout": 15} if _is_sqlite else {}

engine = create_engine(
    settings.database_url,
    connect_args=_connect_args,
    pool_pre_ping=not _is_sqlite,
)

if _is_sqlite:
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=15000")
        cursor.close()

SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_fts(target_engine=engine):
    """Initialize SQLite FTS5 virtual table and sync triggers when running on SQLite."""
    if not str(target_engine.url).startswith("sqlite"):
        return
    with target_engine.begin() as conn:
        conn.execute(
            text(
                "CREATE VIRTUAL TABLE IF NOT EXISTS evidence_fts "
                "USING fts5(evidence_id UNINDEXED, observation, source_id, agent_name, tokenize='porter')"
            )
        )
        conn.execute(
            text(
                "CREATE TRIGGER IF NOT EXISTS evidence_ai AFTER INSERT ON evidence BEGIN "
                "INSERT INTO evidence_fts(evidence_id,observation,source_id,agent_name) "
                "VALUES (new.id,new.observation,new.source_id,new.agent_name); END"
            )
        )
        conn.execute(
            text(
                "CREATE TRIGGER IF NOT EXISTS evidence_ad AFTER DELETE ON evidence BEGIN "
                "DELETE FROM evidence_fts WHERE evidence_id=old.id; END"
            )
        )
        conn.execute(
            text(
                "CREATE TRIGGER IF NOT EXISTS evidence_au AFTER UPDATE ON evidence BEGIN "
                "DELETE FROM evidence_fts WHERE evidence_id=old.id; "
                "INSERT INTO evidence_fts(evidence_id,observation,source_id,agent_name) "
                "VALUES (new.id,new.observation,new.source_id,new.agent_name); END"
            )
        )
        indexed = conn.execute(text("SELECT count(*) FROM evidence_fts")).scalar_one()
        actual = conn.execute(text("SELECT count(*) FROM evidence")).scalar_one()
        if indexed == 0 and actual:
            conn.execute(
                text(
                    "INSERT INTO evidence_fts(evidence_id,observation,source_id,agent_name) "
                    "SELECT id,observation,source_id,agent_name FROM evidence"
                )
            )


def _add_missing_sqlite_columns(conn, dialect) -> None:
    insp = inspect(conn)
    for table in Base.metadata.sorted_tables:
        if not insp.has_table(table.name):
            continue
        existing_cols = {c["name"] for c in insp.get_columns(table.name)}
        for col in table.columns:
            if col.name not in existing_cols:
                col_type = col.type.compile(dialect=dialect)
                default_sql = ""
                if col.default is not None and isinstance(col.default.arg, (str, int, float, bool)):
                    val = col.default.arg
                    if isinstance(val, bool):
                        default_sql = f" DEFAULT {1 if val else 0}"
                    elif isinstance(val, (int, float)):
                        default_sql = f" DEFAULT {val}"
                    else:
                        default_sql = f" DEFAULT '{val}'"
                elif col.nullable:
                    default_sql = " DEFAULT NULL"
                elif "INT" in col_type.upper() or "BOOL" in col_type.upper() or "FLOAT" in col_type.upper():
                    default_sql = " DEFAULT 0"
                else:
                    default_sql = " DEFAULT ''"
                conn.execute(text(f'ALTER TABLE "{table.name}" ADD COLUMN "{col.name}" {col_type}{default_sql}'))


def ensure_schema_columns(target_or_conn=engine):
    """Idempotently create missing tables and add missing SQLite columns when upgrading legacy DBs."""
    from sqlalchemy.engine import Connection

    if isinstance(target_or_conn, Connection):
        Base.metadata.create_all(bind=target_or_conn)
        if target_or_conn.dialect.name == "sqlite":
            _add_missing_sqlite_columns(target_or_conn, target_or_conn.dialect)
        return

    Base.metadata.create_all(bind=target_or_conn)
    if not str(target_or_conn.url).startswith("sqlite"):
        return
    with target_or_conn.begin() as conn:
        _add_missing_sqlite_columns(conn, target_or_conn.dialect)
