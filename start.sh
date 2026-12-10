#!/bin/sh
# Start the complete local console and reuse a matching Flask installation.
set -eu
cd "$(dirname "$0")"
runtime=${PYTHON:-python3}
if ! "$runtime" -c 'import flask; from importlib.metadata import version; assert version("Flask")=="3.1.3"' 2>/dev/null; then
    [ -x .venv/bin/python ] || "$runtime" -m venv .venv
    runtime=.venv/bin/python
    "$runtime" -m pip install -r requirements.txt
fi
exec "$runtime" -m backend.app
