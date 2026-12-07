#!/usr/bin/env bash
# ide-build-image.sh — construit sindia-ide-base en local (Podman rootless).
#
# Construction locale SEULEMENT : aucun registre, aucun push (y compris CI).
# Plafond taille : IDE_IMAGE_MAX_MB (défaut 2500 = 2,5 Go).
#
# Usage :
#   ./scripts/ide-build-image.sh           # build + contrôle taille
#   ./scripts/ide-build-image.sh --check   # contrôle image déjà taguée (pas de rebuild)
#
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CONTAINERFILE="${ROOT}/backend/ide/image/Containerfile"
SPEC="${ROOT}/backend/ide/ide.spec.json"

IMAGE_NAME="${IDE_IMAGE_NAME:-sindia-ide-base}"
IMAGE_VERSION="${IDE_IMAGE_VERSION:-}"
if [[ -z "${IMAGE_VERSION}" && -f "${SPEC}" ]]; then
  IMAGE_VERSION="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("version","0.1.0"))' "${SPEC}")"
fi
IMAGE_VERSION="${IMAGE_VERSION:-0.1.0}"
TAG_VERSION="${IMAGE_NAME}:${IMAGE_VERSION}"
TAG_LATEST="${IMAGE_NAME}:latest"
# Tag qualifié local (défaut IDE_IMAGE) — évite short-name → registry.
TAG_LOCALHOST="localhost/${IMAGE_NAME}:${IMAGE_VERSION}"
TAG_LOCALHOST_LATEST="localhost/${IMAGE_NAME}:latest"

MAX_MB="${IDE_IMAGE_MAX_MB:-2500}"
CHECK_ONLY=0
PULL_POLICY="${IDE_BUILD_PULL:-never}"

usage() {
  sed -n '2,12p' "$0" | sed 's/^# \?//'
}

for arg in "$@"; do
  case "${arg}" in
    -h|--help) usage; exit 0 ;;
    --check) CHECK_ONLY=1 ;;
    --pull=*) PULL_POLICY="${arg#--pull=}" ;;
    *)
      echo "argument inconnu : ${arg}" >&2
      usage >&2
      exit 2
      ;;
  esac
done

if ! command -v podman >/dev/null 2>&1; then
  echo "podman introuvable (rootless requis pour make ide-image)." >&2
  exit 1
fi

if [[ ! -f "${CONTAINERFILE}" ]]; then
  echo "Containerfile manquant : ${CONTAINERFILE}" >&2
  exit 1
fi

bytes_to_mb() {
  # taille Podman en octets → Mo (arrondi supérieur)
  python3 -c 'import math,sys; print(int(math.ceil(int(sys.argv[1]) / (1024 * 1024))))' "$1"
}

check_size() {
  local ref="$1"
  local size_b size_mb
  size_b="$(podman image inspect --format '{{.Size}}' "${ref}")"
  size_mb="$(bytes_to_mb "${size_b}")"
  echo "==> Taille ${ref} : ${size_mb} Mo (plafond IDE_IMAGE_MAX_MB=${MAX_MB})"
  if (( size_mb > MAX_MB )); then
    echo "ÉCHEC : image ${size_mb} Mo > plafond ${MAX_MB} Mo." >&2
    exit 1
  fi
}

echo "==> Image cible : ${TAG_VERSION} (+ ${TAG_LATEST}, ${TAG_LOCALHOST})"
echo "==> Containerfile : ${CONTAINERFILE}"
echo "==> Pull policy : ${PULL_POLICY} (base déjà locale attendue si never)"
echo "==> Aucun push registre."

if [[ "${CHECK_ONLY}" -eq 0 ]]; then
  # --pull=never : n'atteint pas de registre si la base digest est déjà locale.
  # Pour un premier build, tirer la base à la main puis relancer, ou :
  #   IDE_BUILD_PULL=missing ./scripts/ide-build-image.sh
  podman build \
    --pull="${PULL_POLICY}" \
    -f "${CONTAINERFILE}" \
    -t "${TAG_VERSION}" \
    -t "${TAG_LATEST}" \
    -t "${TAG_LOCALHOST}" \
    -t "${TAG_LOCALHOST_LATEST}" \
    "${ROOT}/backend/ide/image"
else
  if ! podman image exists "${TAG_LOCALHOST}" && ! podman image exists "${TAG_VERSION}"; then
    echo "Image absente : ${TAG_LOCALHOST} (lance sans --check)." >&2
    exit 1
  fi
fi

check_size "${TAG_LOCALHOST}"

echo "==> podman system df"
podman system df || true

echo
echo "OK. Pour l'API :"
echo "  IDE_IMAGE=${TAG_LOCALHOST}"
echo "Aucun registre n'a été contacté en écriture."
