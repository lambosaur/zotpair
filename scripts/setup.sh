#!/usr/bin/env bash
# Set up the development environment on this machine. Requires only git and pixi. Safe to run again.
set -euo pipefail
cd "$(dirname "$0")/.." || exit 1

command -v git >/dev/null 2>&1 || { echo "git not found"; exit 1; }
command -v pixi >/dev/null 2>&1 || {
  echo "pixi not found. Install it, then run 'make setup' again:"
  echo "  brew install pixi        (macOS)"
  echo "  curl -fsSL https://pixi.sh/install.sh | sh"
  exit 1
}

pixi install
pixi run setup-hooks

echo
bash scripts/doctor.sh || true
