#!/usr/bin/env bash
# srv_start.sh VENV APPDIR LOG WAITURL -- <reflex args> : VENV/bin/reflex <args> in APPDIR, in its own session.
# Prints PGID= (pass it to srv_stop.sh) and waits for WAITURL like start_bg.sh.
set -u
VENV=$1; APPDIR=$2; LOG=$3; URL=$4; shift 5
APPDIR=$APPDIR exec "$(dirname "$0")/start_bg.sh" "$LOG" "$URL" -- "$VENV/bin/reflex" "$@"
