#!/usr/bin/env bash
# env-diff.sh — clés présentes dans backend/.env.example mais absentes de backend/.env.
# Lecture seule : imprime UNIQUEMENT les noms de clés (jamais les valeurs, jamais '=').
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
EXAMPLE="${ROOT}/backend/.env.example"
ENV_FILE="${ROOT}/backend/.env"

if [[ ! -f "${EXAMPLE}" ]]; then
  echo "backend/.env.example introuvable" >&2
  exit 1
fi

# Extraire les noms de clés (lignes KEY=…, hors commentaires).
# cut -d= -f1 → nom seul, jamais la valeur.
extract_keys() {
  local f="$1"
  [[ -f "${f}" ]] || return 0
  grep -E '^[A-Za-z_][A-Za-z0-9_]*=' "${f}" | cut -d= -f1 | sort -u
}

# F19 — défauts post-test changés + rotation mots de passe.
echo "NOTE: installations existantes — fixer HITL_AUTO_ACCEPT=0 et WORLD_PREDICT_ACTIVE=0 (défauts changés)." >&2
echo "NOTE: rotation mots de passe — changer POSTGRES_PASSWORD, NEO4J_PASSWORD, REDIS_PASSWORD, AUTH_SECRET s'ils sont encore les défauts .env.example." >&2

# Signaler les clés encore à la valeur d'exemple dangereuse (nom seul, jamais la valeur).
if [[ -f "${ENV_FILE}" ]]; then
  while IFS= read -r key; do
    case "${key}" in
      POSTGRES_PASSWORD|NEO4J_PASSWORD|REDIS_PASSWORD|AUTH_SECRET|JWT_SECRET)
        ex_line="$(grep -E "^${key}=" "${EXAMPLE}" 2>/dev/null | head -1 || true)"
        env_line="$(grep -E "^${key}=" "${ENV_FILE}" 2>/dev/null | head -1 || true)"
        if [[ -n "${ex_line}" && -n "${env_line}" && "${ex_line}" == "${env_line}" ]]; then
          echo "WARN: ${key} encore égal au défaut .env.example — à rotator." >&2
        fi
        ;;
    esac
  done < <(extract_keys "${EXAMPLE}")
fi

if [[ ! -f "${ENV_FILE}" ]]; then
  extract_keys "${EXAMPLE}"
  exit 0
fi

comm -23 <(extract_keys "${EXAMPLE}") <(extract_keys "${ENV_FILE}")
