"""Entorno de Alembic: usa el motor y los modelos de la aplicación."""
from alembic import context

from app import models  # noqa: F401  (registra todas las tablas en Base.metadata)
from app.models import calendar, documents, finance, hr, operations  # noqa: F401
from app.core.db import Base, engine

target_metadata = Base.metadata


def run_migrations_online():
    conn = context.config.attributes.get("connection")
    if conn is not None:  # llamado desde la aplicación (app/core/migrate.py) con una conexión abierta
        context.configure(connection=conn, target_metadata=target_metadata, render_as_batch=conn.dialect.name == "sqlite",
                          compare_type=True)
        with context.begin_transaction():
            context.run_migrations()
        return
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata,
                          render_as_batch=connection.dialect.name == "sqlite", compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


def run_migrations_offline():
    context.configure(url=str(engine.url), target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
