import csv
from pathlib import Path
from collections import Counter

FILES = [
    Path("olp-en-cefrj/A1-B2.csv"),
    Path("olp-en-cefrj/C1-C2.csv"),
]

CEFR_ORDER = ["A1", "A2", "B1", "B2", "C1", "C2"]

total = Counter()

for filepath in FILES:
    if not filepath.exists():
        print(f"File not found: {filepath}")
        continue

    with filepath.open(encoding="utf-8") as f:
        reader = csv.DictReader(f)
        counts = Counter(row["CEFR"].strip() for row in reader)

    print(f"\n{filepath}:")
    for level in CEFR_ORDER:
        if level in counts:
            print(f"  {level}: {counts[level]:>5}")
    total += counts

print(f"\n{'='*30}")
print("Total across all files:")
for level in CEFR_ORDER:
    print(f"  {level}: {total[level]:>5}")
print(f"  {'-'*14}")
print(f"  All: {sum(total.values()):>5}")
