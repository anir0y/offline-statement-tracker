#!/usr/bin/env bash
# Launch the Streamlit app using the project venv interpreter, NEVER the
# system `streamlit` shell wrapper (which is shebanged to a different Python
# that may not have all dependencies).
#
# Usage: ./run.sh [--port 8501]
set -euo pipefail

cd "$(dirname "$0")"

if [[ ! -x ".venv/bin/python" ]]; then
  echo "Missing .venv. Bootstrap with:"
  echo "  python3 -m venv .venv && .venv/bin/pip install -r requirements.txt"
  exit 1
fi

# Kill any existing streamlit on the same port so we never end up with the
# system python3.13 binary serving the page.
PORT="${PORT:-8501}"
if lsof -nP -iTCP:"$PORT" -sTCP:LISTEN >/dev/null 2>&1; then
  echo "→ stopping existing streamlit on port $PORT"
  pkill -9 -f "streamlit run" || true
  sleep 1
fi

echo "→ launching from $(./.venv/bin/python -c 'import sys;print(sys.executable)')"
exec .venv/bin/python -m streamlit run src/ost/app.py \
    --server.port "$PORT" \
    --server.headless true \
    "$@"
