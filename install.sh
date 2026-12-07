#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET_DIR="${HOME}/.local/bin"
TARGET_BIN="${TARGET_DIR}/agyo"

mkdir -p "${TARGET_DIR}"
chmod +x "${SCRIPT_DIR}/agyo"
ln -sfn "${SCRIPT_DIR}/agyo" "${TARGET_BIN}"

echo "Installed agyo -> ${TARGET_BIN}"
if ! command -v agyo >/dev/null 2>&1; then
  echo "Note: add ${TARGET_DIR} to your PATH:"
  echo "  export PATH=\"\$HOME/.local/bin:\$PATH\""
fi
