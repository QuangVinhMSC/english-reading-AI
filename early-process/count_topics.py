import csv
from pathlib import Path
from collections import Counter

FILES = [
    Path("olp-en-cefrj/A1-B2.csv"),
    Path("olp-en-cefrj/C1-C2.csv"),
]

TOPIC_ALIASES = {"topic", "coreinventory 1", "coreinventory 2", "threshold", "notes"}


def count_topic_words(filepath: Path) -> None:
    print(f"\n{'='*60}")
    print(f"File: {filepath}")

    with filepath.open(encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    columns = reader.fieldnames or []
    print(f"Columns: {columns}")
    print(f"Total words: {len(rows)}")

    topic_cols = [c for c in columns if c.lower() in TOPIC_ALIASES]

    if not topic_cols:
        print("No 'topic' column found.")
        return

    for col in topic_cols:
        words_with_topic = [r for r in rows if r[col].strip()]
        words_without_topic = [r for r in rows if not r[col].strip()]
        topic_counts = Counter(r[col].strip() for r in words_with_topic)

        print(f"\nColumn '{col}':")
        print(f"  With topic   : {len(words_with_topic)}")
        print(f"  Without topic: {len(words_without_topic)}")
        if topic_counts:
            print("  Top topics:")
            for topic, count in topic_counts.most_common(10):
                print(f"    {count:4d}  {topic}")


for file in FILES:
    if file.exists():
        count_topic_words(file)
    else:
        print(f"\nFile not found: {file}")
