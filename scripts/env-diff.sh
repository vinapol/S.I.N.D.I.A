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

# Défauts post-test changés : les installs existantes peuvent encore avoir =1.
echo "NOTE: installations existantes — fixer HITL_AUTO_ACCEPT=0 et WORLD_PREDICT_ACTIVE=0 (défauts changés)." >&2

# Extraire les noms de clés (lignes KEY=…, hors commentaires).
# cut -d= -f1 → nom seul, jamais la valeur.
extract_keys() {
  local f="$1"
  [[ -f "${f}" ]] || return 0
  grep -E '^[A-Za-z_][A-Za-z0-9_]*=' "${f}" | cut -d= -f1 | sort -u
}

if [[ ! -f "${ENV_FILE}" ]]; then
  extract_keys "${EXAMPLE}"
  exit 0
fi

comm -23 <(extract_keys "${EXAMPLE}") <(extract_keys "${ENV_FILE}")
