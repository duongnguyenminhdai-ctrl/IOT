import logging
import os
from sqlalchemy import create_engine, text
from sqlalchemy.orm import declarative_base, sessionmaker
from app.config import settings

logger = logging.getLogger("database")

# Ensure data directory exists
os.makedirs(os.path.dirname(settings.DATABASE_URL.replace("sqlite:///", "")), exist_ok=True)
os.makedirs(settings.SNAPSHOT_DIR, exist_ok=True)

engine = create_engine(
    settings.DATABASE_URL,
    connect_args={"check_same_thread": False} if "sqlite" in settings.DATABASE_URL else {},
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


_migrations_checked = False


def ensure_sqlite_migrations(force: bool = False):
    """Idempotently adds new nullable V2 columns to existing SQLite tables without breaking old data."""
    global _migrations_checked
    if _migrations_checked and not force:
        return
    if "sqlite" not in settings.DATABASE_URL:
        _migrations_checked = True
        return
    new_columns = [
        ("event_uid", "VARCHAR(64)"),
        ("alert_level", "VARCHAR(32)"),
        ("peak_score", "FLOAT"),
        ("reason_code", "VARCHAR(120)"),
        ("is_simulated", "BOOLEAN DEFAULT 0"),
        ("resolved_at", "DATETIME"),
    ]
    with engine.begin() as conn:
        rows = conn.execute(text("PRAGMA table_info(incidents)")).fetchall()
        if not rows:
            return
        existing_cols = {r[1] for r in rows}
        for col_name, col_type in new_columns:
            if col_name not in existing_cols:
                conn.execute(text(f"ALTER TABLE incidents ADD COLUMN {col_name} {col_type}"))
                logger.info(f"Applied idempotent SQLite migration: added incidents.{col_name}")
    _migrations_checked = True


def get_db():
    ensure_sqlite_migrations()
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
