#!/usr/bin/env bash
# Run the app on this machine, with settings from .env.
#
#   DRY_RUN=1 MODE=sleep ./scripts/run_local.sh
#
# Anything set on the command line wins over .env.
# Give it another script to run that one with the same settings:
#
#   ./scripts/run_local.sh scripts/get_refresh_token.py
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

if [[ ! -f .env ]]; then
  echo "No .env file. Run: cp .env.example .env   then fill it in." >&2
  exit 2
fi
if [[ ! -x .venv/bin/python ]]; then
  echo "No .venv. Run: python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt" >&2
  exit 2
fi

# Read NAME=value lines as plain text, so nothing in .env is run as a command.
while IFS= read -r line || [[ -n "$line" ]]; do
  line="${line%$'\r'}" # in case the file was saved on Windows
  [[ "$line" =~ ^[A-Za-z_][A-Za-z0-9_]*= ]] || continue
  name="${line%%=*}"
  value="${line#*=}"
  if [[ "$value" =~ ^\"(.*)\"$ || "$value" =~ ^\'(.*)\'$ ]]; then
    value="${BASH_REMATCH[1]}"
  fi
  if [[ -z "${!name+set}" ]]; then
    export "$name=$value"
  fi
done < .env

exec .venv/bin/python "${@:-src/main.py}"
