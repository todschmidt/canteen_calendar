"""Legacy TV display entry point — delegates to cdr_mtn_tv events renderer.

Keeps the old cwd behavior: writes/shows canteenmonthlyposter.jpg here so
existing README / muscle memory still work, without maintaining a second
generator.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from PIL import Image

SCRIPT_DIR = Path(__file__).resolve().parent
CDR_MTN_TV = SCRIPT_DIR.parent / "cdr_mtn_tv"
sys.path.insert(0, str(CDR_MTN_TV))

from events_display.render import render_events  # noqa: E402
from paths import load_config, root_path  # noqa: E402

OUTPUT_IMAGE = SCRIPT_DIR / "canteenmonthlyposter.jpg"


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="export-events",
        description="Generate the canteen monthly events poster",
    )
    parser.add_argument(
        "-d",
        "--debug",
        action="count",
        default=0,
        help="Enable debug output",
    )
    parser.add_argument(
        "--no-show",
        action="store_true",
        help="Do not open an image viewer after generating",
    )
    args = parser.parse_args()

    config = load_config()
    render_events(config=config, debug=args.debug)

    portrait = root_path(
        config.get("output", {}).get(
            "monthly_poster", "output/canteenmonthlyposter.jpg"
        )
    )
    if not portrait.is_file():
        print(f"ERROR: expected portrait at {portrait}", file=sys.stderr)
        return 1

    shutil.copy2(portrait, OUTPUT_IMAGE)
    print(f"Copied monthly poster to {OUTPUT_IMAGE}")

    if not args.no_show:
        with Image.open(OUTPUT_IMAGE) as img:
            img.show()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
