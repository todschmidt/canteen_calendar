"""Render the portrait monthly poster and upload it to Proton Drive via rclone.

Used by the Wednesday afternoon cron. Render failures exit non-zero; rclone
upload failures are logged and ignored so TV/cron stay healthy without Drive.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from events_display.render import render_events  # noqa: E402
from paths import load_config, root_path  # noqa: E402


def _upload_poster(local_path: Path, config: dict) -> None:
    pd = config.get("proton_drive") or {}
    if not pd.get("enabled", False):
        print("proton_drive.enabled is false - skipping upload")
        return

    rclone = shutil.which("rclone")
    if not rclone:
        print("WARN: rclone not found on PATH - skipping Proton Drive upload")
        return

    remote = pd.get("rclone_remote", "protondrive")
    remote_dir = (pd.get("remote_dir") or "My files/Calendar").strip("/")
    remote_name = pd.get("remote_filename", "canteenmonthlyposter.jpg")
    dest = f"{remote}:{remote_dir}/{remote_name}"

    if not local_path.is_file():
        print(f"WARN: poster missing at {local_path} - skipping upload")
        return

    # Delete first so we create a fresh encrypted object. Overwriting an
    # existing Proton Drive revision via rclone often yields files the
    # official web/app clients cannot decrypt ("Item cannot be decrypted").
    print(f"Removing prior remote file (if any): {dest}")
    try:
        subprocess.run(
            [rclone, "deletefile", dest],
            check=False,
            capture_output=True,
            text=True,
            timeout=120,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"WARN: remote delete skipped: {exc}")

    cmd = [
        rclone,
        "copyto",
        str(local_path),
        dest,
        "--retries",
        "2",
        "--low-level-retries",
        "2",
    ]
    print(f"Uploading {local_path} -> {dest}")
    try:
        result = subprocess.run(
            cmd,
            check=False,
            capture_output=True,
            text=True,
            timeout=300,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"WARN: Proton Drive upload failed: {exc}")
        return

    if result.returncode != 0:
        err = (result.stderr or result.stdout or "").strip()
        print(f"WARN: rclone exited {result.returncode}: {err}")
        return

    print("Proton Drive upload OK")



def main() -> int:
    config = load_config()
    render_events(config=config)
    portrait = root_path(
        config.get("output", {}).get(
            "monthly_poster", "output/canteenmonthlyposter.jpg"
        )
    )
    _upload_poster(portrait, config)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
