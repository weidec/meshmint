#!/usr/bin/env sh
# MeshMint launcher (macOS / Linux). Extra arguments are passed to "serve".
set -eu
cd "$(dirname "$0")"

if [ -n "${MESHMINT_PYTHON:-}" ]; then
  PY="$MESHMINT_PYTHON"
elif command -v python3 >/dev/null 2>&1; then
  PY=python3
elif command -v python >/dev/null 2>&1; then
  PY=python
else
  echo "MeshMint needs Python 3.10 or newer." >&2
  exit 1
fi

exec "$PY" -m meshmint serve "$@"
