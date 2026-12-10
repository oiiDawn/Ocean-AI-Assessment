#!/bin/sh
# Install locked frontend dependencies, type-check the UI, and serve it with Flask.
set -eu
cd "$(dirname "$0")"
[ -x .venv/bin/python ] || "${PYTHON:-python3}" -m venv .venv
.venv/bin/python -m pip install --disable-pip-version-check -r requirements.txt
npm --prefix frontend ci --include=dev --prefer-offline --no-audit --no-fund
npm --prefix frontend run build
exec .venv/bin/python -m backend.app
