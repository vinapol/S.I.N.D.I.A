#!/usr/bin/env bash
# Garde avant `make up` : refuse SINDIA_BIND_ADDR hors loopback avec secrets faibles
# (aligné sur backend/app/startup_guard.py — M10).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ENV_FILE="${ENV_FILE:-$ROOT/backend/.env}"

if [[ -f "$ENV_FILE" ]]; then
  # shellcheck disable=SC1090
  set -a
  # shellcheck disable=SC1091
  . "$ENV_FILE"
  set +a
fi

BIND_ADDR="${SINDIA_BIND_ADDR:-127.0.0.1}"
case "${BIND_ADDR}" in
  ""|127.0.0.1|localhost|::1)
    echo "OK  SINDIA_BIND_ADDR=${BIND_ADDR:-127.0.0.1} (loopback)"
    exit 0
    ;;
esac

allow="$(echo "${SINDIA_ALLOW_INSECURE:-0}" | tr '[:upper:]' '[:lower:]')"
if [[ "$allow" == "1" || "$allow" == "true" || "$allow" == "yes" || "$allow" == "on" ]]; then
  echo "ATTENTION : SINDIA_BIND_ADDR=${BIND_ADDR} + SINDIA_ALLOW_INSECURE=1 (réseau de confiance)."
  exit 0
fi

# Secrets faibles / défauts connus
weak=0
reasons=()

pg="${POSTGRES_PASSWORD:-}"
if [[ -z "$pg" && -n "${DATABASE_URL:-}" ]]; then
  # postgresql://user:pass@host/db
  pg="$(printf '%s' "$DATABASE_URL" | sed -n 's|^[^:]*://[^:]*:\([^@]*\)@.*|\1|p')"
fi
if [[ -z "$pg" || "$pg" == "sindia" ]]; then
  weak=1
  reasons+=("Postgres (POSTGRES_PASSWORD / DATABASE_URL défaut ou vide)")
fi

neo="${NEO4J_PASSWORD:-}"
if [[ -z "$neo" || "$neo" == "sindia" ]]; then
  weak=1
  reasons+=("Neo4j (NEO4J_PASSWORD défaut ou vide)")
fi

redis="${REDIS_PASSWORD:-}"
if [[ -z "$redis" ]]; then
  # redis://:pass@host ou redis://host sans auth
  if [[ -n "${REDIS_URL:-}" ]]; then
    redis="$(printf '%s' "$REDIS_URL" | sed -n 's|^[^:]*://:\([^@]*\)@.*|\1|p')"
  fi
fi
if [[ -z "$redis" ]]; then
  weak=1
  reasons+=("Redis (REDIS_PASSWORD vide)")
fi

boot="${AUTH_BOOTSTRAP_PASSWORD:-}"
if [[ "$boot" == "change-me-now" ]]; then
  weak=1
  reasons+=("AUTH_BOOTSTRAP_PASSWORD encore « change-me-now »")
fi

echo "ATTENTION : SINDIA_BIND_ADDR=${BIND_ADDR} expose les ports hors loopback."
if [[ "$weak" -eq 1 ]]; then
  echo "[sécurité] make up refusé — secrets faibles avec bind hors loopback :"
  for r in "${reasons[@]}"; do
    echo "  - $r"
  done
  echo "  Changer les secrets, revenir à 127.0.0.1, ou SINDIA_ALLOW_INSECURE=1."
  exit 1
fi

echo "OK  bind hors loopback avec secrets non triviaux."
exit 0
