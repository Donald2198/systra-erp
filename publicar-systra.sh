#!/usr/bin/env bash
# SyStra ERP - enlace público temporal (Mac / Linux) con Cloudflare Quick Tunnel
set -e
cd "$(dirname "$0")/backend"
PY=$(command -v python3 || command -v python || true)
[ -z "$PY" ] && { echo "Instale Python 3.11 o superior: https://www.python.org/downloads/"; exit 1; }
if [ ! -x .venv/bin/python ]; then "$PY" -m venv .venv; .venv/bin/python -m pip install -q --upgrade pip; .venv/bin/python -m pip install -r requirements.txt; fi
CF=$(command -v cloudflared || true)
[ -z "$CF" ] && { echo "Instale cloudflared: https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/downloads/ (Mac: brew install cloudflared)"; exit 1; }
if [ ! -f protegido.txt ]; then
  echo "Cualquiera con el enlace verá el inicio de sesión. Defina contraseñas nuevas (8+ caracteres, mayúscula y número)."
  read -rp "Nueva contraseña para admin@systra.local: " A; read -rp "Nueva contraseña para los usuarios demo: " B
  .venv/bin/python tools/proteger.py "$A" "$B" && echo ok > protegido.txt
fi
.venv/bin/python -m uvicorn app.main:app --port 8000 & SRV=$!
trap 'kill $SRV' EXIT
sleep 25
echo "Comparta la dirección que termina en .trycloudflare.com (funciona mientras esta terminal siga abierta)."
"$CF" tunnel --url http://localhost:8000
