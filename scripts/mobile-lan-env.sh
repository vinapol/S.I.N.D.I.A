#!/usr/bin/env bash
# Détecte l'IPv4 LAN du poste et upsert EXPO_PUBLIC_API_BASE dans mobile/.env.
# Usage :
#   ./scripts/mobile-lan-env.sh          # écrit mobile/.env
#   ./scripts/mobile-lan-env.sh --print  # affiche uniquement l'URL
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ENV_FILE="$ROOT/mobile/.env"
PORT="${BACKEND_PORT:-8000}"
PRINT_ONLY=0

if [[ "${1:-}" == "--print" ]]; then
  PRINT_ONLY=1
elif [[ -n "${1:-}" ]]; then
  echo "usage: $0 [--print]" >&2
  exit 2
fi

# IPv4 privée : 10/8, 172.16/12, 192.168/16
_is_private_ipv4() {
  local ip="$1"
  [[ "$ip" =~ ^10\.([0-9]{1,3}\.){2}[0-9]{1,3}$ ]] && return 0
  [[ "$ip" =~ ^192\.168\.([0-9]{1,3}\.)[0-9]{1,3}$ ]] && return 0
  if [[ "$ip" =~ ^172\.([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})$ ]]; then
    local second="${BASH_REMATCH[1]}"
    (( second >= 16 && second <= 31 )) && return 0
  fi
  return 1
}

detect_lan_ip() {
  local ip=""
  if command -v ip >/dev/null 2>&1; then
    # Ex. : "1.1.1.1 via … src 192.168.1.16 uid …"
    ip="$(ip route get 1.1.1.1 2>/dev/null \
      | awk '{ for (i = 1; i <= NF; i++) if ($i == "src") { print $(i + 1); exit } }')" || true
    # N'accepter que du RFC1918 (évite 1.0.0.127 / IP publiques parasites)
    if [[ -n "$ip" ]] && ! _is_private_ipv4 "$ip"; then
      ip=""
    fi
  fi
  if [[ -z "$ip" ]]; then
    local candidate
    # shellcheck disable=SC2046
    for candidate in $(hostname -I 2>/dev/null || true); do
      if [[ "$candidate" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]] \
        && _is_private_ipv4 "$candidate"; then
        ip="$candidate"
        break
      fi
    done
  fi
  # Fallback : interface Wi-Fi / eth up
  if [[ -z "$ip" ]] && command -v ip >/dev/null 2>&1; then
    local candidate
    while read -r candidate; do
      if _is_private_ipv4 "$candidate"; then
        ip="$candidate"
        break
      fi
    done < <(ip -4 -o addr show scope global 2>/dev/null | awk '{print $4}' | cut -d/ -f1)
  fi
  printf '%s' "$ip"
}

IP="$(detect_lan_ip)"
if [[ -z "$IP" ]]; then
  echo "erreur: aucune IPv4 LAN détectée (Wi-Fi/Ethernet requis ; pas d'adresse privée)." >&2
  exit 1
fi

URL="http://${IP}:${PORT}"

if [[ "$PRINT_ONLY" -eq 1 ]]; then
  printf '%s\n' "$URL"
  exit 0
fi

mkdir -p "$(dirname "$ENV_FILE")"
touch "$ENV_FILE"

tmp="$(mktemp)"
awk -v url="$URL" '
  BEGIN { done = 0 }
  /^EXPO_PUBLIC_API_BASE=/ {
    print "EXPO_PUBLIC_API_BASE=" url
    done = 1
    next
  }
  { print }
  END {
    if (!done) {
      if (NR > 0) print ""
      print "EXPO_PUBLIC_API_BASE=" url
    }
  }
' "$ENV_FILE" > "$tmp"
mv "$tmp" "$ENV_FILE"

echo "→ EXPO_PUBLIC_API_BASE=${URL}  (${ENV_FILE})"
