import sqlite3
from pathlib import Path

BASE = Path(__file__).parent

for db, table in [("words.db", "words"), ("grammar.db", "grammar")]:
    conn = sqlite3.connect(BASE / db)
    conn.execute(f"UPDATE {table} SET weight = 1.0")
    count = conn.execute(f"SELECT changes()").fetchone()[0]
    conn.commit()
    conn.close()
    print(f"{db}: {count} rows reset to 1.0")
