"""Neon PostgreSQL compatibility, URL normalization, and empty-DB Alembic migration tests."""

from pathlib import Path
from unittest.mock import patch

import sqlalchemy as sa
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect

from alembic import command
from backend.core.config import settings
from backend.core.database import Base, normalize_database_url
from backend.models.chunk import DocumentChunk


def test_normalize_database_url_for_neon_and_sqlite() -> None:
    """Normalizes postgres:// and postgresql:// URLs to postgresql+psycopg2:// while preserving SSL params."""
    assert (
        normalize_database_url("postgres://user:pass@ep-demo-pooler.us-east-2.aws.neon.tech/neondb?sslmode=require")
        == "postgresql+psycopg2://user:pass@ep-demo-pooler.us-east-2.aws.neon.tech/neondb?sslmode=require"
    )
    assert (
        normalize_database_url("postgresql://user:pass@ep-demo.us-east-2.aws.neon.tech/neondb?sslmode=require")
        == "postgresql+psycopg2://user:pass@ep-demo.us-east-2.aws.neon.tech/neondb?sslmode=require"
    )
    assert (
        normalize_database_url("postgresql+psycopg2://user:pass@host:5432/db")
        == "postgresql+psycopg2://user:pass@host:5432/db"
    )
    assert normalize_database_url("sqlite:///./patient360_dev.db") == "sqlite:///./patient360_dev.db"


def test_chunk_metadata_uses_dialect_neutral_json() -> None:
    """Ensures DocumentChunk.metadata_json uses sqlalchemy.JSON rather than SQLite-only dialect JSON."""
    col_type = DocumentChunk.__table__.c.metadata_json.type
    assert isinstance(col_type, sa.JSON)
    assert col_type.__class__.__module__ == "sqlalchemy.sql.sqltypes"


def test_alembic_upgrade_head_on_empty_database(tmp_path: Path) -> None:
    """Verifies a completely empty database upgrades cleanly through all Alembic revisions to head."""
    empty_db = tmp_path / "empty_neon_sim.db"
    db_url = f"sqlite:///{empty_db.as_posix()}"

    alembic_cfg = Config("alembic.ini")
    script_dir = ScriptDirectory.from_config(alembic_cfg)
    heads = script_dir.get_heads()
    assert heads == ["3f7a9c1d2e40"]

    with patch.object(settings, "DATABASE_URL", db_url):
        command.upgrade(alembic_cfg, "head")

    eng = create_engine(db_url)
    tables = set(inspect(eng).get_table_names())
    expected_tables = set(Base.metadata.tables.keys()) | {"alembic_version"}
    assert expected_tables.issubset(tables)

    # Verify idempotent re-execution succeeds and downgrade/upgrade round-trips cleanly
    with patch.object(settings, "DATABASE_URL", db_url):
        command.upgrade(alembic_cfg, "head")
        command.downgrade(alembic_cfg, "base")
        command.upgrade(alembic_cfg, "head")

    tables_after = set(inspect(eng).get_table_names())
    assert expected_tables.issubset(tables_after)
