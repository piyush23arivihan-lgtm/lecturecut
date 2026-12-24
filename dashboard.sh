#!/usr/bin/env bash
cd "$(dirname "$0")"
if [ ! -x ".venv/bin/python" ]; then
  echo "Setup has not been run yet. Run ./install.sh first."; exit 1
fi
exec .venv/bin/python -m lecturecut dashboard
