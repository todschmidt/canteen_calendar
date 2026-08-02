#!/usr/bin/env bash
# One-time Proton Drive (rclone) setup for cdr_mtn_tv on the Pi.
#
# Run as cdr_mtn_tv (not root):
#   bash scripts/setup_proton_drive.sh
#
# Proton Drive uses username + password (+ optional 2FA), not OAuth.
# Do NOT run: rclone authorize protondrive  (that fails with "can't authorize fs")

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
echo "  2. Prefer matching recent rclone versions on Pi and your laptop."
echo ""
echo "Auth (not OAuth):"
echo "  rclone config"
echo "  → n → name: ${REMOTE_NAME} → type: protondrive"
echo "  → Proton username + password (+ 2FA code if prompted)"
echo ""
echo "  Or: rclone config create ${REMOTE_NAME} protondrive \\"
echo "        username 'you@example.com' \\"
echo "        password \"\$(rclone obscure 'YOUR_PASSWORD')\""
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
echo "If Drive shows 'Item cannot be decrypted', delete the remote file and"
echo "re-publish (see README troubleshooting). Prefer delete-then-copyto."
echo ""
echo "Cron (Wed 15:30) is installed by install_pi.sh."
echo "Upload failures are logged and do not fail the job."
