#!/usr/bin/env bash
# Garde uvicorn vivant : crash / kill → relance. Sans --reload (stable).
# Un seul watch à la fois (flock) pour éviter 2 uvicorn sur :8000.
#
# Restart policy (heap natif) :
# - exit 137 / message `free(): corrupted unsorted chunks` = worker tué (malloc).
# - On relance systématiquement après 2s ; TTS/STT restent isolés (subprocess).
# - Toujours UVICORN_WORKERS=1 (défaut) : multi-workers + onnx/torch = corruption.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT/backend"
# shellcheck disable=SC1091
set -a && . ./.env && set +a
export LEVEL2_ENABLED="${LEVEL2_ENABLED:-1}"
PY="$ROOT/.venv/bin/python"
LOG="${BACKEND_WATCH_LOG:-/tmp/sindia-uvicorn.log}"
PORT="${BACKEND_PORT:-8000}"
HOST="${BACKEND_HOST:-0.0.0.0}"
# Forcer 1 worker même si l'env demande plus (libs natives).
WORKERS="${UVICORN_WORKERS:-1}"
if [[ "$WORKERS" != "1" ]]; then
  echo "[watch] UVICORN_WORKERS=$WORKERS ignoré → 1 (fiabilité heap natif)"
  WORKERS=1
fi
LOCK="${BACKEND_WATCH_LOCK:-/tmp/sindia-backend-watch.lock}"

exec 9>"$LOCK"
if ! flock -n 9; then
  echo "[watch] déjà actif (lock $LOCK) — abandon"
  exit 0
fi

echo "[watch] backend :$PORT workers=$WORKERS (sans --reload) — log $LOG — Ctrl-C pour arrêter"

_cleanup() {
  echo "[watch] stop"
  pkill -f "uvicorn main:app --host" >/dev/null 2>&1 || true
  exit 0
}
trap _cleanup INT TERM

# Tue les orphelins avant la boucle
pkill -f "uvicorn main:app --host" >/dev/null 2>&1 || true
fuser -k "${PORT}/tcp" >/dev/null 2>&1 || true
sleep 1

while true; do
  if curl -sf --max-time 2 "http://127.0.0.1:${PORT}/health" >/dev/null 2>&1; then
    # Santé OK mais ce n'est pas nous → attendre (autre process)
    sleep 5
    continue
  fi

  fuser -k "${PORT}/tcp" >/dev/null 2>&1 || true
  sleep 1

  echo "[watch] $(date -Iseconds) start uvicorn → $LOG"
  : >"$LOG"
  "$PY" -m uvicorn main:app \
    --host "$HOST" \
    --port "$PORT" \
    --workers "$WORKERS" \
    --timeout-keep-alive 75 \
    >>"$LOG" 2>&1 || true
  code=$?
  echo "[watch] $(date -Iseconds) exit=$code — relance dans 2s"
  sleep 2
done
