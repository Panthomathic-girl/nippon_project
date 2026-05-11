from collections.abc import Generator

from sqlalchemy import create_engine, text, inspect
from sqlalchemy.orm import declarative_base, sessionmaker
from loguru import logger

from config import settings

engine = create_engine(
    settings.DATABASE_URL,
    pool_pre_ping=True,
    pool_size=20,          # Maximum 20 persistent connections
    max_overflow=10,       # Allow 10 extra connections during spikes
    pool_recycle=300,      # Recycle stale connections every 5 minutes
    pool_timeout=30,       # Wait max 30s for a connection, then error (not hang forever)
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db() -> Generator:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _column_exists(conn, table: str, column: str) -> bool:
    """Check whether a column already exists in a table via information_schema."""
    result = conn.execute(
        text(
            "SELECT 1 FROM information_schema.columns "
            "WHERE table_name = :table AND column_name = :column"
        ),
        {"table": table, "column": column},
    )
    return result.fetchone() is not None


def _run_migrations() -> None:
    """Run lightweight column-level migrations that create_all cannot handle."""
    migrations = [
        {
            "table": "documents",
            "column": "upload_source",
            "sql": "ALTER TABLE documents ADD COLUMN upload_source VARCHAR(20) DEFAULT 'manual'",
        },
    ]

    with engine.connect() as conn:
        for mig in migrations:
            try:
                if not _column_exists(conn, mig["table"], mig["column"]):
                    conn.execute(text(mig["sql"]))
                    conn.commit()
                    logger.info(f"  ✅ Migration: Added '{mig['column']}' column to {mig['table']} table.")
                else:
                    logger.debug(f"  ⏩ Column '{mig['column']}' already exists in {mig['table']} — skipping.")
            except Exception as exc:
                exc_str = str(exc).lower()
                if "insufficientprivilege" in exc_str or "permission denied" in exc_str or "must be owner" in exc_str:
                    logger.warning(
                        f"  ⚠️  Cannot add column '{mig['column']}' to {mig['table']}: insufficient privileges. "
                        f"Ask a DB admin to run:  {mig['sql']};"
                    )
                    # Don't crash — the app will handle the missing column gracefully
                else:
                    logger.error(f"  ❌ Migration failed for {mig['table']}.{mig['column']}: {exc}")
                    raise


def init_db() -> None:
    import data_ingestion.models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    _run_migrations()
