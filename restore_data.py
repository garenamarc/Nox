import json
import sqlite3
import time
from pathlib import Path

BASE_DIR = Path(__file__).parent
DB_PATH = BASE_DIR / "shadow_pass.db"
BACKUP_FILE = BASE_DIR / "backup_data.json"


def main():
    if not BACKUP_FILE.exists():
        print("Aucun fichier backup_data.json trouvé.")
        return

    raw = json.loads(BACKUP_FILE.read_text(encoding="utf-8"))
    tables = raw.get("tables", {})
    conn = sqlite3.connect(DB_PATH)

    for table_name, rows in tables.items():
        if not rows:
            continue
        cols = list(rows[0].keys())
        placeholders = ", ".join(["?"] * len(cols))
        col_names = ", ".join(cols)
        for r in rows:
            vals = [r.get(c) for c in cols]
            conn.execute(f"INSERT OR IGNORE INTO {table_name} ({col_names}) VALUES ({placeholders})", vals)

    conn.commit()
    conn.close()
    print(f"Restauration terminée à {time.strftime('%Y-%m-%d %H:%M:%S')}.")


if __name__ == "__main__":
    main()
