"""Configuración central de SyStra ERP (variables de entorno con prefijo SYSTRA_)."""
from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SYSTRA_", env_file=".env", extra="ignore")

    app_name: str = "SyStra ERP"
    version: str = "0.7.0"
    # PostgreSQL en producción: postgresql+psycopg://user:pass@host:5432/systra
    database_url: str = f"sqlite:///{BASE_DIR / 'systra.db'}"
    secret_key: str = "CAMBIAR-ESTA-CLAVE-EN-PRODUCCION"
    access_token_minutes: int = 60 * 8
    storage_dir: Path = BASE_DIR / "storage"
    frontend_dist: Path = BASE_DIR.parent / "frontend" / "dist"
    cors_origins: list[str] = ["http://localhost:5173"]
    # Al arrancar: crea tablas, catálogo, roles y usuario admin si la BD está vacía
    auto_init: bool = True
    load_demo_on_init: bool = True
    admin_email: str = "admin@systra.local"
    admin_password: str = "Admin123*"
    # Usuario contador independiente (rol Contador) que se crea al iniciar si no existe
    accountant_email: str = "contador@systra.local"
    accountant_password: str = "Contador123*"
    accountant_name: str = "Contador General"
    # Contraseña de los usuarios de demostración (alias@demo.systra.local)
    demo_password: str = "Demo1234*"

    # Correo saliente (SMTP) para recordatorios e invitaciones. Sin smtp_host los correos quedan en la bandeja de salida
    # (pendientes) y se envían cuando se configure. Gmail: smtp.gmail.com, puerto 587, usuario y "contraseña de aplicación".
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_starttls: bool = True
    smtp_ssl: bool = False  # puerto 465
    # URL pública del sistema, para enlaces dentro de los correos (p. ej. https://systra-erp.onrender.com)
    public_url: str = ""
    # Tarea periódica en el servidor: recordatorios de calendario y envío de la bandeja de salida cada minuto
    scheduler_enabled: bool = True
    scheduler_seconds: int = 60

    @field_validator("database_url")
    @classmethod
    def _driver(cls, v: str) -> str:
        """Acepta las URL que entregan los proveedores (postgres://…) y usa el controlador psycopg 3."""
        for prefix in ("postgres://", "postgresql://"):
            if v.startswith(prefix):
                return "postgresql+psycopg://" + v[len(prefix):]
        return v


@lru_cache
def get_settings() -> Settings:
    return Settings()
