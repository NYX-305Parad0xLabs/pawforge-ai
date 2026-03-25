from __future__ import annotations

from datetime import datetime
from pathlib import Path
import shutil

from pawforge_ai.domain import database


def _timestamp() -> str:
    return datetime.utcnow().strftime("%Y%m%d%H%M%S")


def backup_database() -> None:
    url = database.DATABASE_URL
    if not url.startswith("sqlite:///"):
        print("Backup currently supports only SQLite databases. Skipping.")
        return
    source = Path(url.replace("sqlite:///", ""))
    if not source.exists():
        print("No database file found to backup.")
        return
    target_dir = Path("backups/db")
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / f"pawforge_db_{_timestamp()}.sqlite3"
    shutil.copy2(source, target)
    print(f"Copied database to {target}")


def backup_exports() -> None:
    source = Path("exports/openclaw")
    if not source.exists():
        print("No exports to backup.")
        return
    target = Path("backups/exports") / _timestamp()
    shutil.copytree(source, target, dirs_exist_ok=True)
    print(f"Exported OpenClaw bundle to {target}")


if __name__ == "__main__":
    backup_database()
    backup_exports()
