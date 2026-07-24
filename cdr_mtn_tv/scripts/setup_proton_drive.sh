#!/usr/bin/env bash
# One-time Proton Drive (rclone) setup for cdr_mtn_tv on the Pi.
#
# Run as cdr_mtn_tv (not root):
#   bash scripts/setup_proton_drive.sh
#
# Requires a desktop/browser once for auth (use rclone authorize on a laptop,
# then paste the token into the Pi's rclone config).

set -euo pipefail

INSTALL_DIR="$(cd "$(dirname "$0")/.." && pwd)"
REMOTE_NAME="protondrive"

echo "=== Proton Drive setup (rclone) ==="

if ! command -v rclone >/dev/null 2>&1; then
  echo "rclone not found. Install the latest binary (apt is often too old):"
  echo "  curl https://rclone.org/install.sh | sudo bash"
  exit 1
fi

echo "rclone: $(rclone version | head -1)"
echo ""
echo "Before configuring:"
echo "  1. Log into Proton Drive once in a browser (creates encryption keys)."
echo "  2. Prefer matching rclone versions on Pi and your laptop."
echo ""
echo "Headless auth tip:"
echo "  On a machine with a browser:  rclone authorize protondrive"
echo "  On this Pi during config:     answer n to auto-config, paste token."
echo ""

if rclone listremotes 2>/dev/null | grep -qx "${REMOTE_NAME}:"; then
  echo "Remote '${REMOTE_NAME}:' already exists."
  echo "Test with: rclone lsd ${REMOTE_NAME}:'My files'"
else
  echo "Starting rclone config for remote name '${REMOTE_NAME}'..."
  echo "Storage type: Proton Drive  (type protondrive)"
  rclone config create "${REMOTE_NAME}" protondrive || rclone config
fi

echo ""
echo "Creating remote folder My files/Calendar (ok if it already exists)..."
rclone mkdir "${REMOTE_NAME}:My files/Calendar" || true

echo ""
echo "Manual publish test:"
echo "  cd ${INSTALL_DIR}"
echo "  ./venv/bin/python scripts/publish_monthly_poster.py"
echo ""
echo "Cron (Wed 15:30) is installed by install_pi.sh."
echo "Upload failures are logged and do not fail the job."
