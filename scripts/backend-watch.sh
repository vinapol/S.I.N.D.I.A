#!/usr/bin/env bash
# Garde uvicorn vivant (crash natif → relance). Idéal pour une nuit L2.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT/backend"
# shellcheck disable=SC1091
set -a && . ./.env && set +a
export LEVEL2_ENABLED="${LEVEL2_ENABLED:-1}"
PY="$ROOT/.venv/bin/python"
echo "[watch] backend :8000 (sans --reload) — Ctrl-C pour arrêter"
while true; do
  fuser -k 8000/tcp >/dev/null 2>&1 || true
  sleep 1
  echo "[watch] $(date -Iseconds) start uvicorn"
  "$PY" -m uvicorn main:app --host 0.0.0.0 --port 8000 || true
  code=$?
  echo "[watch] $(date -Iseconds) exit=$code — relance dans 3s"
  sleep 3
done
