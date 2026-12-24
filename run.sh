#!/usr/bin/env bash
# Mac / Linux: installs on first run, indexes the policies, starts the server.
set -e
cd "$(dirname "$0")"
PY=${PYTHON:-python3}
"$PY" -c 'import sys; sys.exit(sys.version_info < (3, 10))' || { echo "Python 3.10 or newer is required."; exit 1; }
[ -d .venv ] || "$PY" -m venv .venv
.venv/bin/python -m pip install -q -r requirements.txt
[ -f .env ] || { cp .env.example .env; echo "Created .env - add your API key there for written answers."; }
.venv/bin/python -m app.cli ingest || echo "Some files were not indexed (see above). Starting anyway."
echo "Open http://127.0.0.1:${PORT:-8000}"
exec .venv/bin/python -m app.cli serve --port "${PORT:-8000}"
