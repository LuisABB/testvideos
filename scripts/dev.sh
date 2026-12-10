#!/bin/sh
# Arranca backend y frontend de desarrollo en un solo proceso.
set -eu
ROOT=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
cd "$ROOT"

if [ ! -f .env ]; then
  cp .env.example .env
fi
if [ ! -d .venv ]; then
  python3 -m venv .venv
  .venv/bin/pip install -r backend/requirements.txt
fi
if [ ! -d frontend/node_modules ]; then
  (cd frontend && npm install --legacy-peer-deps)
fi

HOST=${APP_HOST:-127.0.0.1}
PORT=${APP_PORT:-8000}
BACKEND_PID=
FRONTEND_PID=

cleanup() {
  if [ -n "$BACKEND_PID" ] && kill -0 "$BACKEND_PID" 2>/dev/null; then
    kill "$BACKEND_PID" 2>/dev/null || true
  fi
  if [ -n "$FRONTEND_PID" ] && kill -0 "$FRONTEND_PID" 2>/dev/null; then
    kill "$FRONTEND_PID" 2>/dev/null || true
  fi
  wait 2>/dev/null || true
}
trap cleanup EXIT INT TERM

.venv/bin/uvicorn app.main:app --app-dir backend --host "$HOST" --port "$PORT" --reload &
BACKEND_PID=$!

(cd frontend && npm run dev) &
FRONTEND_PID=$!

echo "Backend:  http://${HOST}:${PORT}"
echo "Frontend: http://127.0.0.1:5173"
echo "Ctrl+C para detener ambos."

wait
