#!/usr/bin/env bash
# Start the Image -> 3D Studio server (Linux / WSL2).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
[ -x "$ROOT/.venv/bin/python" ] || { echo "Run scripts/install.sh first."; exit 1; }
cd "$ROOT/server"
exec "$ROOT/.venv/bin/python" -m app.main
