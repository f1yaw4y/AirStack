#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT_DIR="${ROOT_DIR}/release"
STAMP="$(date +%Y%m%d-%H%M%S)"
NAME="airstack-source-${STAMP}.tar.gz"
OUT_PATH="${OUT_DIR}/${NAME}"

mkdir -p "${OUT_DIR}"

tar --exclude='alt-software' \
    --exclude='.venv' \
    --exclude='__pycache__' \
    --exclude='*.pyc' \
    --exclude='*.zip' \
    --exclude='*.tar.gz' \
    --exclude='release' \
    -czf "${OUT_PATH}" \
    -C "${ROOT_DIR}" \
    .

sha256sum "${OUT_PATH}" > "${OUT_PATH}.sha256"
echo "Created ${OUT_PATH}"
echo "Checksum ${OUT_PATH}.sha256"

