"""Migraciones de esquema con Alembic, aplicadas automáticamente al arrancar.

Casos:
  * Base vacía: se crea todo el esquema con las migraciones (alembic upgrade head).
  * Base ya gestionada por Alembic (tabla alembic_version): se aplican las migraciones pendientes.
  * Base creada por una versión anterior a Alembic (v0.5 o previas, sin alembic_version): se completan las tablas y
    columnas que falten como antes y se marca la revisión actual (stamp head); desde ahí se usan migraciones.
"""
import logging
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import inspect

from .db import engine

log = logging.getLogger("systra")
BACKEND = Path(__file__).resolve().parents[2]


def alembic_config() -> Config:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    return cfg


def head_revision() -> str:
    return ScriptDirectory.from_config(alembic_config()).get_current_head()


def current_revision() -> str | None:
    with engine.connect() as conn:
        return MigrationContext.configure(conn).get_current_revision()


def upgrade(legacy_sync=None) -> str:
    """Lleva la base a la última revisión. legacy_sync() completa el esquema de bases anteriores a Alembic."""
    cfg = alembic_config()
    tables = set(inspect(engine).get_table_names())
    legacy = "alembic_version" not in tables and bool(tables)
    if legacy and legacy_sync:
        legacy_sync()
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        if legacy:
            command.stamp(cfg, "head")
            log.info("Base existente sin control de versiones: marcada en la revisión %s", head_revision())
        else:
            command.upgrade(cfg, "head")
    return current_revision()
