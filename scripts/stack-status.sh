#!/usr/bin/env bash
# Diagnostic stack : ENGINE (docker|podman) + COMPOSE + ports + /health.
# Aligné Makefile : docker en priorité ; surcharge via ENGINE / COMPOSE.
# Pour `podman compose` : paquet `podman-compose` (Debian/Ubuntu :
#   sudo apt install podman-compose).
set -uo pipefail
cd "$(dirname "$0")/.."

# I22 — préférer SINDIA_ENGINE / SINDIA_COMPOSE (pas ENGINE générique).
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

echo "== $ENGINE =="
if "$ENGINE" info >/dev/null 2>&1; then
  echo OK
else
  if [[ "$ENGINE" == "podman" ]]; then
    echo "KO — podman info a échoué (installe podman / vérifie le socket)"
  else
    echo "KO — lance: sudo systemctl start docker"
  fi
fi

echo "== compose ($COMPOSE) =="
# shellcheck disable=SC2086  # COMPOSE = "docker compose" | "podman compose"
$COMPOSE ps -a 2>/dev/null || true

echo "== ports =="
for spec in "5433:postgres" "6335:qdrant" "7474:neo4j-http" "7687:neo4j-bolt" "6380:redis" "8000:backend" "5175:frontend"; do
  port=${spec%%:*}; name=${spec##*:}
  if timeout 1 bash -c "echo >/dev/tcp/127.0.0.1/$port" 2>/dev/null; then echo "OK  $name :$port"; else echo "KO  $name :$port"; fi
done
echo "== health =="
curl -sf --max-time 2 http://127.0.0.1:8000/health && echo || echo "backend health KO"
