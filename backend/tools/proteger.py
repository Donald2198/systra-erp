"""Cambia la contraseña del superadministrador y de los usuarios demo antes de publicar SyStra en internet.

Uso: python tools/proteger.py "ClaveAdmin" "ClaveUsuariosDemo"
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.db import SessionLocal  # noqa: E402
from app.core.errors import BusinessError  # noqa: E402
from app.core.security import hash_password, validate_password_strength  # noqa: E402
from app.main import init_db  # noqa: E402
from app.models import User  # noqa: E402

if len(sys.argv) != 3:
    sys.exit(__doc__)
admin_pw, demo_pw = sys.argv[1], sys.argv[2]
try:
    validate_password_strength(admin_pw)
    validate_password_strength(demo_pw)
except BusinessError as e:
    sys.exit(f"Contraseña no válida: {e.message}")
init_db()
with SessionLocal() as db:
    admin = db.scalar(select(User).where(User.email == get_settings().admin_email))
    admin.password_hash = hash_password(admin_pw)
    n = 0
    for u in db.scalars(select(User).where(User.email.like("%@demo.systra.local"))):
        u.password_hash = hash_password(demo_pw)
        n += 1
    db.commit()
print(f"Listo: contraseña del administrador y de {n} usuarios demo actualizadas.")
