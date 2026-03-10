#!/usr/bin/env bash
set -euo pipefail

REPO_URL="${REPO_URL:-https://github.com/your-org/AirStack.git}"
REPO_REF="${REPO_REF:-main}"
DEST_DIR="${DEST_DIR:-/opt/AirStack}"
INSTALL_IFACE="${1:-wlan0mon}"

if [[ "${EUID}" -ne 0 ]]; then
  echo "Run as root: sudo REPO_URL=... ./scripts/bootstrap_install.sh [iface]"
  exit 1
fi

apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y git

rm -rf "${DEST_DIR}"
git clone --branch "${REPO_REF}" --depth 1 "${REPO_URL}" "${DEST_DIR}"

cd "${DEST_DIR}"
chmod +x ./install.sh
./install.sh "${INSTALL_IFACE}"

echo "Bootstrap install complete."
echo "Repo: ${REPO_URL}@${REPO_REF}"
echo "Install iface: ${INSTALL_IFACE}"

