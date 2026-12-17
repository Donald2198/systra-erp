#!/usr/bin/env bash
# SyStra ERP - demo local (Mac / Linux)
set -e
cd "$(dirname "$0")/backend"
PY=$(command -v python3 || command -v python || true)
if [ -z "$PY" ]; then echo "Instale Python 3.11 o superior: https://www.python.org/downloads/"; exit 1; fi
if [ ! -x .venv/bin/python ]; then
  echo "Preparando SyStra ERP por primera vez (1 a 3 minutos)..."
  "$PY" -m venv .venv
  .venv/bin/python -m pip install --upgrade pip >/dev/null
  .venv/bin/python -m pip install -r requirements.txt
fi
echo "Abriendo http://localhost:8000  ·  Usuario: admin@systra.local  ·  Contraseña: Admin123*"
( sleep 25; (command -v open >/dev/null && open http://localhost:8000) || (command -v xdg-open >/dev/null && xdg-open http://localhost:8000) || true ) &
exec .venv/bin/python -m uvicorn app.main:app --port 8000
