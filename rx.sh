#!/usr/bin/env bash
# Run a command inside one of the sample apps, using a reflex checkout's environment.
# usage: REFLEX_REPO=/path/to/reflex ./rx.sh <appdir> <command...>
#   e.g. REFLEX_REPO=~/src/reflex ./rx.sh apps/app3 reflex run --env prod --backend-port 8104
set -euo pipefail
: "${REFLEX_REPO:?set REFLEX_REPO to a reflex checkout of the PR head, with uv sync done}"
cd "$1"; shift
exec uv run --project "$REFLEX_REPO" --no-sync "$@"
