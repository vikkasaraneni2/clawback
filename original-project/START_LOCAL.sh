#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
if ! command -v tesseract >/dev/null 2>&1; then
  echo "Tesseract is required. See README.md for the one-time installation."
  exit 1
fi
if [ ! -d .venv ]; then
  python3 -m venv .venv
  .venv/bin/python -m pip install -r requirements.txt
fi
exec .venv/bin/python -m clawback.web.app "$@"
