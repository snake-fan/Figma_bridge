#!/bin/bash
# Figma Agent Bridge — double-click launcher (macOS)
cd "$(dirname "$0")" || exit 1
if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3 was not found."
  echo "Install it from https://www.python.org/downloads/  (or run: xcode-select --install)"
  read -n 1 -s -r -p "Press any key to close..."
  exit 1
fi
exec python3 figma_bridge.py serve
