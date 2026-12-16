import json
import os
import sqlite3
import time
from pathlib import Path

BASE_DIR = Path(__file__).parent
DB_PATH = BASE_DIR / "shadow_pass.db"
OUT_FILE = BASE_DIR / "backup_data.json"
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()


def export_sqlite() -> dict:
    if not DB_PATH.exists():
        return {"exported_at": int(time.time()), "tables": {}}
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    tables = {}
    for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
        name = row["name"]
        if name.startswith("sqlite_"):
            continue
        tables[name] = [dict(r) for r in conn.execute(f"SELECT * FROM {name}").fetchall()]
    conn.close()
    return {"exported_at": int(time.time()), "source": "sqlite", "tables": tables}


def main():
    payload = export_sqlite()
    OUT_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Export terminé : {OUT_FILE}")


if __name__ == "__main__":
    main()
