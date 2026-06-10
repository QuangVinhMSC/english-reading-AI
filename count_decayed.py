import sqlite3
from pathlib import Path

BASE = Path(__file__).parent

for db, table in [("words.db", "words"), ("grammar.db", "grammar")]:
    conn = sqlite3.connect(BASE / db)
    total   = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    decayed = conn.execute(f"SELECT COUNT(*) FROM {table} WHERE weight < 1.0").fetchone()[0]
    conn.close()
    print(f"{db}: {decayed} / {total} decayed")
