from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

from config import settings

engine = create_engine(settings.DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db() -> Generator:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    import data_ingestion.models  # noqa: F401

    Base.metadata.create_all(bind=engine)

    # ── Migration: Add upload_source column if missing ──
    # create_all won't add columns to existing tables, so we do it manually.
    try:
        with engine.connect() as conn:
            conn.execute(
                __import__("sqlalchemy").text(
                    "ALTER TABLE documents ADD COLUMN upload_source VARCHAR(20) DEFAULT 'manual'"
                )
            )
            conn.commit()
            print("  ✅ Migration: Added 'upload_source' column to documents table.")
    except Exception:
        # Column already exists — safe to ignore
        pass
