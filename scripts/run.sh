#!/bin/sh
# Arranca Marco solo en esta máquina.
set -eu
ROOT=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
cd "$ROOT"
if [ ! -d .venv ]; then
  python3 -m venv .venv
  .venv/bin/pip install -r backend/requirements.txt
fi
if [ ! -d frontend/node_modules ]; then
  (cd frontend && npm install --legacy-peer-deps)
fi
(cd frontend && npm run build)
HOST=${APP_HOST:-127.0.0.1}
PORT=${APP_PORT:-8000}
exec .venv/bin/uvicorn app.main:app --app-dir backend --host "$HOST" --port "$PORT"
