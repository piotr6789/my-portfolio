#!/usr/bin/env python3
"""Back up, verify and restore the real data by hand (the app also does it daily by itself).

    python scripts/backup.py create  [--data data]
    python scripts/backup.py verify  [archive]        # restores into a temp folder and checks it
    python scripts/backup.py restore <archive>        # stop the app first; old data is moved aside

Run it from ``backend/`` with ``uv run python ../scripts/backup.py ...`` so the package is importable.
"""

import argparse
import sys
from pathlib import Path

from myportfolio.services import backup

DATABASE = "myportfolio.db"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("command", choices=["create", "verify", "restore"])
    parser.add_argument("archive", nargs="?", type=Path)
    parser.add_argument("--data", type=Path, default=Path("data"))
    args = parser.parse_args(argv)
    database = args.data / DATABASE
    try:
        if args.command == "create":
            info = backup.backup_and_verify(args.data, database)
            print(f"backup written and restore-tested: {info.path}")
        elif args.command == "verify":
            archive = args.archive or (backup.list_backups(args.data) or [None])[0]
            if archive is None:
                print("no backups found", file=sys.stderr)
                return 1
            path = archive if isinstance(archive, Path) else archive.path
            print(f"{path}: OK, {backup.verify_backup(path)} ledger entries")
        else:
            if args.archive is None:
                parser.error("restore needs an archive")
            backup.restore_backup(args.archive, args.data, database)
            print("restored; the previous data was moved to a 'replaced-*' folder inside the data directory")
    except backup.BackupError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
