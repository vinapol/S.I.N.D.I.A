#!/usr/bin/env bash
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

echo "== 1. Docker daemon =="
if ! docker info >/dev/null 2>&1; then
  echo "Docker down → sudo systemctl start docker"
  sudo systemctl start docker
  sleep 2
fi
docker info >/dev/null
echo "OK docker"

echo "== 2. Compose up =="
docker compose up -d
docker compose ps -a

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
