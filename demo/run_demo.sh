#!/usr/bin/env bash
# title: run_demo.sh — start the pyverdex web app on the bundled demo project
# summary: Syncs the Python environment, builds the web app if it has not been built, then serves demo/sample_app on HOST:PORT (default 127.0.0.1:8000) until stopped.
# effect: writes
# rerun: unsafe
#
# Launch the pyverdex web app against the bundled demo project.
#
#   ./demo/run_demo.sh            # http://127.0.0.1:8000
#   PORT=9000 ./demo/run_demo.sh
[ "${KEEL_CHILD_ENV-}" = "$$" ] || exec python3 "$(dirname "$0")/../scripts/child_exec.py" "$0" "$@"
. "$(dirname "$0")/../scripts/exit_codes.sh"
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

export PATH="$HOME/.local/bin:$PATH"
# pick up an nvm node if present (frontend build only)
if [ -d "$HOME/.nvm/versions/node" ]; then
  NODE_DIR="$(ls -d "$HOME"/.nvm/versions/node/*/bin 2>/dev/null | sort -V | tail -1 || true)"
  [ -n "${NODE_DIR:-}" ] && export PATH="$NODE_DIR:$PATH"
fi

HOST="${HOST:-127.0.0.1}"
PORT="${PORT:-8000}"

echo "[pyverdex demo] syncing python env…"
uv sync >/dev/null

if [ ! -f src/pyverdex/server/dist/index.html ]; then
  if command -v npm >/dev/null 2>&1; then
    echo "[pyverdex demo] building web frontend…"
    ( cd src/frontend/react-vite && npm install --no-fund --no-audit && npm run build )
  else
    echo "[pyverdex demo] WARNING: frontend not built and npm not found — API only."
  fi
fi

echo "[pyverdex demo] → http://$HOST:$PORT   (project: demo/sample_app)"
status=0
uv run pyverdex serve demo/sample_app --host "$HOST" --port "$PORT" || status=$?
exit_passthrough "$status"
