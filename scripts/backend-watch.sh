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
PY="$ROOT/.venv/bin/python"
LOG="${BACKEND_WATCH_LOG:-/tmp/sindia-uvicorn.log}"
PORT="${BACKEND_PORT:-8000}"
HOST="${BACKEND_HOST:-127.0.0.1}"
# Garde démarrage backend (app/startup_guard.py)
export SINDIA_HOST="${SINDIA_HOST:-$HOST}"
if [[ "$HOST" == "0.0.0.0" || "$HOST" == "::" ]]; then
  echo "[watch] ⚠ écoute LAN ($HOST) — AUTH_ENABLED=1 + mot de passe non trivial requis"
fi
LOCK="${BACKEND_WATCH_LOCK:-/tmp/sindia-backend-watch.lock}"
PID_FILE="${BACKEND_WATCH_PID:-/tmp/sindia-backend-watch.pid}"

_load_env() {
  # shellcheck disable=SC1091
  set -a && . ./.env && set +a
  export LEVEL2_ENABLED="${LEVEL2_ENABLED:-1}"
  # Forcer 1 worker même si l'env demande plus (libs natives).
  WORKERS="${UVICORN_WORKERS:-1}"
  if [[ "$WORKERS" != "1" ]]; then
    echo "[watch] UVICORN_WORKERS=$WORKERS ignoré → 1 (fiabilité heap natif)"
    WORKERS=1
  fi
}

_kill_port_uvicorn() {
  # Tue tout uvicorn déjà lié au port du projet (orphelins / ancien watch).
  fuser -k "${PORT}/tcp" >/dev/null 2>&1 || true
  pkill -f "uvicorn main:app --host .* --port ${PORT}" >/dev/null 2>&1 || true
  pkill -f "uvicorn main:app --host" >/dev/null 2>&1 || true
}

_load_env

exec 9>"$LOCK"
if ! flock -n 9; then
  echo "[watch] déjà actif (lock $LOCK) — abandon"
  exit 0
fi

echo $$ >"$PID_FILE"
echo "[watch] backend :$PORT workers=$WORKERS (sans --reload) — log $LOG — pid $$ — Ctrl-C pour arrêter"
echo "[watch] tip: make backend-restart  → tue uvicorn, ce watch relance (recharge .env + code)"

_cleanup() {
  echo "[watch] stop"
  _kill_port_uvicorn
  rm -f "$PID_FILE"
  exit 0
}
trap _cleanup INT TERM

# Tue les orphelins avant la boucle (port projet + flock déjà pris)
_kill_port_uvicorn
sleep 1

while true; do
  if curl -sf --max-time 2 "http://127.0.0.1:${PORT}/health" >/dev/null 2>&1; then
    # Santé OK (notre process ou autre) → attendre
    sleep 5
    continue
  fi

  _kill_port_uvicorn
  sleep 1

  # Recharge .env à chaque démarrage (clés / chemins sans relancer le watch)
  _load_env

  echo "[watch] $(date -Iseconds) start uvicorn → $LOG"
  : >"$LOG"
  "$PY" -m uvicorn main:app \
    --host "$HOST" \
    --port "$PORT" \
    --workers "$WORKERS" \
    --timeout-keep-alive 75 \
    >>"$LOG" 2>&1 &
  UV_PID=$!
  echo "$UV_PID" >"$PID_FILE"
  wait "$UV_PID" || true
  code=$?
  echo "[watch] $(date -Iseconds) exit=$code — relance dans 2s"
  sleep 2
done
