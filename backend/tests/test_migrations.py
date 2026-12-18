"""Alembic: la base de pruebas se creó con las migraciones y el esquema coincide con los modelos."""
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext

from app.core import migrate
from app.core.db import Base, engine


def test_database_at_head(client):
    assert migrate.current_revision() == migrate.head_revision()


def test_models_match_migrations(client):
    with engine.connect() as conn:
        ctx = MigrationContext.configure(conn, opts={"compare_type": False})
        diff = [d for d in compare_metadata(ctx, Base.metadata)
                if not (isinstance(d, tuple) and d[0] in ("remove_table",) and d[1].name == "alembic_version")]
    assert diff == [], diff
