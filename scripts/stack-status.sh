#!/usr/bin/env bash
set -uo pipefail
cd "$(dirname "$0")/.."
echo "== docker =="
docker info >/dev/null 2>&1 && echo OK || { echo KO — lance: sudo systemctl start docker; }
echo "== compose =="
docker compose ps -a 2>/dev/null || true
echo "== ports =="
for spec in "5433:postgres" "6335:qdrant" "7474:neo4j-http" "7687:neo4j-bolt" "6380:redis" "8000:backend" "5175:frontend"; do
  port=${spec%%:*}; name=${spec##*:}
  if timeout 1 bash -c "echo >/dev/tcp/127.0.0.1/$port" 2>/dev/null; then echo "OK  $name :$port"; else echo "KO  $name :$port"; fi
done
echo "== health =="
curl -sf --max-time 2 http://127.0.0.1:8000/health && echo || echo "backend health KO"
