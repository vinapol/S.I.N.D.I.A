#!/usr/bin/env bash
# lexicon-export.sh — exporte en lecture seule la surcouche active d'un utilisateur.
# Usage : ./scripts/lexicon-export.sh --user <id>
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
USER_ID=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --user)
      USER_ID="${2:-}"
      shift 2
      ;;
    -h|--help)
      echo "Usage: $0 --user <id>" >&2
      exit 0
      ;;
    *)
      echo "argument inconnu: $1" >&2
      exit 2
      ;;
  esac
done

if [[ -z "${USER_ID}" ]]; then
  echo "requis: --user <id>" >&2
  exit 2
fi

PY=""
for cand in \
  "${ROOT}/.venv/bin/python" \
  "${ROOT}/venv/bin/python"
do
  if [[ -x "${cand}" ]]; then
    PY="${cand}"
    break
  fi
done
if [[ -z "${PY}" ]]; then
  PY="$(command -v python3 || command -v python || true)"
fi
if [[ -z "${PY}" ]]; then
  echo "interpréteur Python introuvable" >&2
  exit 1
fi

cd "${ROOT}/backend"
export PYTHONPATH=.
export LEXICON_EXPORT_USER="${USER_ID}"
exec "${PY}" - <<'PY'
import json
import os
import sys

from core.lexicon_entries import export_active

uid = os.environ.get("LEXICON_EXPORT_USER", "").strip()
out = export_active(uid)
if not out.get("ok"):
    print(json.dumps(out, ensure_ascii=False), file=sys.stderr)
    sys.exit(1)
print(json.dumps(out, ensure_ascii=False, indent=2))
PY
