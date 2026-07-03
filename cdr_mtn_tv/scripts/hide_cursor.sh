#!/usr/bin/env bash
# Hide the mouse cursor on kiosk TV displays (unclutter).

set -euo pipefail

export DISPLAY="${DISPLAY:-:0}"
PID_FILE="/run/cdr-mtn-tv/hide-cursor.pid"
mkdir -p "$(dirname "${PID_FILE}")"

if [[ -f "${PID_FILE}" ]] && kill -0 "$(cat "${PID_FILE}")" 2>/dev/null; then
  exit 0
fi

command -v unclutter >/dev/null 2>&1 || exit 0

pkill -x unclutter 2>/dev/null || true
unclutter -idle 0 -root &
echo $! > "${PID_FILE}"
