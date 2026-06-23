#!/usr/bin/env bash
set -euo pipefail

# Point each installed backend at its dedicated interpreter (sed keeps
# models.yaml the single source of truth while remaining image-agnostic).
python_for () { [ -x "/app/envs/$1/bin/python" ] && echo "/app/envs/$1/bin/python" || echo "null"; }

sed -i \
  -e "/id: trellis2/,/settings:/ s|python: null|python: $(python_for trellis2)|" \
  -e "/id: hunyuan3d21/,/settings:/ s|python: null|python: $(python_for hunyuan3d21)|" \
  -e "/id: hunyuan3d2mv/,/settings:/ s|python: null|python: $(python_for hunyuan3d2mv)|" \
  -e "/id: triposg/,/settings:/ s|python: null|python: $(python_for triposg)|" \
  /app/server/models.yaml

cd /app/server
exec /app/.venv/bin/python -m app.main
