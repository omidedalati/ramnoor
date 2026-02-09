#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Purge archived BOMs from the SQLite DB (custom_product_archive).

Safety:
- Creates a timestamped backup by default.
- Requires --yes to actually delete.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import shutil
import sqlite3
from pathlib import Path


def _default_db_path() -> Path:
    # scripts/ -> project root -> instance/app.db
    return Path(__file__).resolve().parents[1] / "instance" / "app.db"


def _table_exists(cur: sqlite3.Cursor, table: str) -> bool:
    cur.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=? LIMIT 1", (table,))
    return cur.fetchone() is not None


def _count(cur: sqlite3.Cursor, table: str) -> int:
    if not _table_exists(cur, table):
        return 0
    cur.execute(f"SELECT COUNT(*) FROM {table}")
    row = cur.fetchone()
    try:
        return int(row[0]) if row else 0
    except Exception:
        return 0


def purge_archived_boms(
    db_path: Path,
    *,
    yes: bool,
    backup: bool,
    vacuum: bool,
) -> bool:
    if not db_path.exists():
        print(f"❌ Database not found: {db_path}")
        return False

    if backup:
        ts = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        backup_path = db_path.with_name(f"{db_path.name}.bak-{ts}")
        shutil.copy2(db_path, backup_path)
        print(f"✅ Backup created: {backup_path}")

    conn = sqlite3.connect(str(db_path))
    try:
        cur = conn.cursor()
        cur.execute("PRAGMA foreign_keys = ON")

        before_arch = _count(cur, "custom_product_archive")
        before_orders = _count(cur, "customer_order")

        print(f"ℹ️  Before: custom_product_archive={before_arch}, customer_order={before_orders}")

        if not yes:
            print("ℹ️  Dry-run (no changes). Use --yes to apply.")
            return True

        if _table_exists(cur, "customer_order"):
            cur.execute("DELETE FROM customer_order")
        if _table_exists(cur, "custom_product_archive"):
            cur.execute("DELETE FROM custom_product_archive")
        conn.commit()

        if vacuum:
            conn.execute("VACUUM")

        after_arch = _count(cur, "custom_product_archive")
        after_orders = _count(cur, "customer_order")
        print(f"✅ After:  custom_product_archive={after_arch}, customer_order={after_orders}")
        return True
    except Exception as e:
        try:
            conn.rollback()
        except Exception:
            pass
        print(f"❌ Purge failed: {e}")
        return False
    finally:
        conn.close()


def main() -> int:
    p = argparse.ArgumentParser(description="Purge archived BOMs (custom_product_archive) from SQLite DB.")
    p.add_argument("--db", type=str, default=str(_default_db_path()), help="Path to SQLite DB (default: instance/app.db)")
    p.add_argument("--yes", action="store_true", help="Actually delete rows (without this, it is a dry-run)")
    p.add_argument("--no-backup", action="store_true", help="Do not create a backup before deleting")
    p.add_argument("--vacuum", action="store_true", help="Run VACUUM after deleting (can take time)")
    args = p.parse_args()

    ok = purge_archived_boms(
        Path(args.db),
        yes=bool(args.yes),
        backup=not bool(args.no_backup),
        vacuum=bool(args.vacuum),
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

