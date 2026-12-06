#!/usr/bin/env bash
# ide-setup-loop.sh — one-shot (Moïse) : sparse ext4 15G sous SINDIA_IDE_ROOT.
#
# Prérequis : sudo, losetup, mkfs.ext4.
# Objectif : plafond disque DUR pour les workspaces IDE (quota soft = IDE_DISK_MB).
#
# Note podman : le store images (~/…/containers/storage) n'est PAS sur ce loop.
# Capacité image store recommandée ~10G (prune régulier : podman system prune -a).
#
# Usage :
#   export SINDIA_IDE_ROOT="${SINDIA_IDE_ROOT:-$HOME/.local/share/sindia-ide}"
#   sudo -E bash scripts/ide-setup-loop.sh
#
set -euo pipefail

ROOT="${SINDIA_IDE_ROOT:-${HOME}/.local/share/sindia-ide}"
IMG="${ROOT}/ide-disk.img"
MNT="${ROOT}/mnt"
SIZE_G="${IDE_LOOP_SIZE_G:-15}"

echo "==> SINDIA_IDE_ROOT=${ROOT}"
echo "==> Image sparse ${SIZE_G}G : ${IMG}"
echo "==> Mount point : ${MNT}"
echo
echo "ATTENTION : nécessite sudo. Le plafond dur est le filesystem du loop ;"
echo "le soft per-workspace reste IDE_DISK_MB (défaut 2048)."
echo "Podman image store : prévoir ~10G ailleurs (pas sur ce loop)."
echo

if [[ "${EUID}" -ne 0 ]]; then
  echo "Relancer avec sudo -E :" >&2
  echo "  sudo -E bash $0" >&2
  exit 1
fi

install -d -m 0755 "${ROOT}"
install -d -m 0755 "${MNT}"

if [[ ! -f "${IMG}" ]]; then
  echo "Création sparse ${SIZE_G}G…"
  truncate -s "${SIZE_G}G" "${IMG}"
  mkfs.ext4 -F -L sindia-ide "${IMG}"
else
  echo "Image existante conservée : ${IMG}"
fi

if mountpoint -q "${MNT}"; then
  echo "Déjà monté : ${MNT}"
else
  LOOP="$(losetup --find --show -- "${IMG}")"
  echo "Loop device : ${LOOP}"
  mount -o defaults "${LOOP}" "${MNT}"
  echo "Monté ${LOOP} -> ${MNT}"
fi

# Workspaces sous le mount
install -d -m 0755 "${MNT}/ws"
# Option : symlink SINDIA_IDE_ROOT/ws -> mnt/ws si on veut garder la racine hors loop
if [[ ! -e "${ROOT}/ws" ]]; then
  ln -s "${MNT}/ws" "${ROOT}/ws" || install -d -m 0755 "${ROOT}/ws"
fi

echo
echo "OK. Pour persister au boot, ajouter une ligne fstab du type :"
echo "  ${IMG}  ${MNT}  ext4  loop,defaults,nofail  0  2"
echo
echo "Puis dans .env :"
echo "  SINDIA_IDE_ROOT=${ROOT}"
echo "  IDE_ENABLED=0   # activer après tests"
echo "  IDE_BACKEND=auto"
echo
echo "Podman : surveiller 'podman system df' — viser <10G d'images inutiles."
