#!/usr/bin/env bash
# Start Reference Studio. Creates its virtualenv on first run.
#
#   reference_studio/scripts/run.sh          # http://localhost:8000
#   PORT=9000 reference_studio/scripts/run.sh
set -euo pipefail

STUDIO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$STUDIO_DIR"

VENV="${REF_STUDIO_VENV:-$HOME/.venv-refstudio}"
if [ ! -x "$VENV/bin/python" ]; then
  echo "[reference studio] creating virtualenv at $VENV"
  python3 -m venv "$VENV"
fi

echo "[reference studio] installing dependencies"
"$VENV/bin/pip" install --quiet --upgrade pip
"$VENV/bin/pip" install --quiet -r requirements.txt

PORT="${PORT:-8000}"
HOST="${HOST:-0.0.0.0}"
echo "[reference studio] listening on http://$HOST:$PORT"
exec "$VENV/bin/python" -m uvicorn app.main:app --host "$HOST" --port "$PORT"
