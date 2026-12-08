#!/usr/bin/env bash
# Remonte la stack données + backend-watch.
# ENGINE/COMPOSE : docker en priorité (défaut) ; surcharge ENGINE=podman /
# COMPOSE="podman compose". Pour Podman : paquet `podman-compose`
# (Debian/Ubuntu : sudo apt install podman-compose).
# Les volumes Docker ne sont pas visibles par Podman — pas de migration.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

echo "== 0. Bind addr =="
BIND_ADDR="${SINDIA_BIND_ADDR:-127.0.0.1}"
case "${BIND_ADDR}" in
  ""|127.0.0.1|localhost|::1)
    echo "OK  SINDIA_BIND_ADDR=${BIND_ADDR:-127.0.0.1} (loopback)"
    ;;
  *)
    echo "ATTENTION : SINDIA_BIND_ADDR=${BIND_ADDR} expose les ports hors loopback."
    echo "  Exige AUTH_ENABLED=1 + secrets non triviaux (ou SINDIA_ALLOW_INSECURE=1)."
    echo "  Si .env existant : faire tourner Postgres/Neo4j/Redis/bootstrap passwords."
    if [[ "${SINDIA_ALLOW_INSECURE:-0}" != "1" && "${SINDIA_ALLOW_INSECURE:-0}" != "true" ]]; then
      # La garde Python (startup_guard) refusera aussi au démarrage API.
      echo "  (docker-up-check continue ; l'API refusera les secrets faibles)"
    fi
    ;;
esac

# I22 — SINDIA_ENGINE prioritaire sur un ENGINE générique d'environnement.
if [[ -n "${SINDIA_ENGINE:-}" ]]; then
  ENGINE="$SINDIA_ENGINE"
elif [[ -z "${ENGINE:-}" ]]; then
  if command -v docker >/dev/null 2>&1; then
    ENGINE=docker
  else
    ENGINE=podman
  fi
fi
case "$ENGINE" in
  docker|podman) ;;
  *) echo "refuse: ENGINE=$ENGINE (attendu docker|podman)" >&2; exit 1;;
esac
COMPOSE="${SINDIA_COMPOSE:-${COMPOSE:-$ENGINE compose}}"

echo "== 1. $ENGINE =="
if ! "$ENGINE" info >/dev/null 2>&1; then
  if [[ "$ENGINE" == "docker" ]]; then
    echo "Docker down → sudo systemctl start docker"
    sudo systemctl start docker
    sleep 2
  else
    echo "KO — $ENGINE info a échoué (pas de systemctl start docker sous Podman)"
    exit 1
  fi
fi
"$ENGINE" info >/dev/null
echo "OK $ENGINE"

echo "== 2. Compose up =="
# shellcheck disable=SC2086
$COMPOSE up -d
# shellcheck disable=SC2086
$COMPOSE ps -a

echo "== 3. Attente healthy =="
for i in $(seq 1 30); do
  ok=1
  for port in 5433 6335 7474 7687 6380; do
    timeout 1 bash -c "echo >/dev/tcp/127.0.0.1/$port" 2>/dev/null || ok=0
  done
  [[ $ok -eq 1 ]] && break
  sleep 2
done

echo "== 4. Ports =="
for spec in "5433:postgres" "6335:qdrant" "7474:neo4j-http" "7687:neo4j-bolt" "6380:redis"; do
  port=${spec%%:*}; name=${spec##*:}
  if timeout 1 bash -c "echo >/dev/tcp/127.0.0.1/$port" 2>/dev/null; then
    echo "OK  $name :$port"
  else
    echo "KO  $name :$port"
  fi
done

echo "== 5. Backend =="
pkill -f "uvicorn main:app" 2>/dev/null || true
pkill -f "backend-watch" 2>/dev/null || true
sleep 1
rm -f /tmp/sindia-backend-watch.lock
nohup make backend-watch >/tmp/sindia-watch.out 2>&1 &
for i in $(seq 1 40); do
  curl -sf --max-time 1 http://127.0.0.1:8000/health >/dev/null && echo "OK  backend :8000" && exit 0
  sleep 1
done
echo "KO  backend :8000 — voir /tmp/sindia-uvicorn.log"
exit 1
