"""Save menu.json with rolling on-disk backups."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

MENU_BACKUP_COUNT = 3


def menu_backup_path(menu_path: Path, slot: int) -> Path:
    return menu_path.parent / f"{menu_path.name}.bak{slot}"


def rotate_menu_backups(menu_path: Path, keep: int = MENU_BACKUP_COUNT) -> None:
    """Shift backups: menu.json -> .bak1 -> .bak2 -> .bak3 (oldest dropped)."""
    if not menu_path.is_file():
        return
    oldest = menu_backup_path(menu_path, keep)
    if oldest.exists():
        oldest.unlink()
    for slot in range(keep - 1, 0, -1):
        src = menu_backup_path(menu_path, slot)
        if not src.exists():
            continue
        src.rename(menu_backup_path(menu_path, slot + 1))
    shutil.copy2(menu_path, menu_backup_path(menu_path, 1))


def save_menu_json(menu_path: Path, menu: dict, *, keep: int = MENU_BACKUP_COUNT) -> None:
    menu_path.parent.mkdir(parents=True, exist_ok=True)
    rotate_menu_backups(menu_path, keep=keep)
    with open(menu_path, "w", encoding="utf-8") as f:
        json.dump(menu, f, indent=2)
        f.write("\n")
