"""
Build words.db from A1-B2.csv and C1-C2.csv.
Usage: python build_db.py
Requires: OPENAI_API_KEY in .env
"""

import csv
import json
import os
import sqlite3
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from openai import OpenAI

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

BASE_DIR = Path(__file__).parent
A1B2_CSV = BASE_DIR / "olp-en-cefrj" / "A1-B2.csv"
C1C2_CSV = BASE_DIR / "olp-en-cefrj" / "C1-C2.csv"
DB_PATH  = BASE_DIR / "words.db"
BATCH_SIZE = 50

CEFR_ORDER = {"A1": 1, "A2": 2, "B1": 3, "B2": 4, "C1": 5, "C2": 6}

# ---------------------------------------------------------------------------
# Domain numbering (order of keys in subdomains.json)
# ---------------------------------------------------------------------------

DOMAIN_NAMES = {
    1: "Science", 2: "Technology", 3: "Health", 4: "Psychology",
    5: "Education", 6: "Environment", 7: "History", 8: "Business",
    9: "Economics", 10: "Sociology", 11: "Law", 12: "Politics",
    13: "Crime", 14: "Culture", 15: "Art", 16: "Media",
    17: "Transportation", 18: "Sports", 19: "Travel", 20: "Architecture",
    21: "General",
}

# Categorical notes from the CSV files → domain number
NOTE_TO_DOMAIN: dict[str, int] = {
    # Science / Technology
    "Scientific development": 1,
    "Technical and legal language": 2,
    # Health
    "Food and drink": 3,
    "Health and body care": 3,
    "foodstuffs": 3,
    "catch (as in a disease)": 3,
    "containing a lot of fat/flavor": 3,
    "covered in batter before frying": 3,
    "pancake batter": 3,
    "coffee grounds": 3,
    "practice of what to do (e.g. in an emergency)": 3,
    # Psychology
    "Adjectives: personality, description, feelings": 4,
    "cause to remember": 4,
    # Education
    "Education": 5,
    "Language": 5,
    "basic quality of a noun": 5,
    "break-time": 5,
    # Environment
    "Weather": 6,
    "House and home, environment": 6,
    "kind of fish": 6,
    "type of bird": 6,
    "young cow": 6,
    # Business / Economics
    "Work and Jobs": 8,
    "Work and jobs": 8,
    "Shopping": 8,
    "Things in the town, shops and shopping": 8,
    "Services": 8,
    "hire": 8,
    # Sociology
    "Nationalities and countries": 10,
    "Family life": 10,
    "Personal identification": 10,
    "Personal information": 10,
    "Relations with other people": 10,
    # Law / Crime
    "Law and order": 11,
    "legal term": 11,
    "assault and battery": 13,
    "beat up": 13,
    "e.g. bribery": 13,
    # Politics / News
    "News, lifestyles and current affairs": 12,
    # Culture
    "Books and literature": 14,
    "Leisure activities": 14,
    "Free time, entertainment": 14,
    "Hobbies and lifestyles": 14,
    "Hobbies and pastimes": 14,
    "Clothes": 14,
    "Daily life": 14,
    "Objects and rooms": 14,
    "Places": 14,
    "run down bar/restaurant": 14,
    "thing you do for fun": 14,
    # Art / Film
    "Arts": 15,
    "Art": 15,
    "Film": 16,
    "hire actors": 16,
    # Media
    "Media": 16,
    # Transportation
    "Ways of travelling": 17,
    "Ways of traveling": 17,
    # Sports
    "Sport and recreation": 18,
    "bounce a basketball": 18,
    "e.g. run a lap": 18,
    "one who bats": 18,
    "series of games/matches": 18,
    # Travel
    "Travel": 19,
    "Travel and services vocab": 19,
    "Holidays": 19,
    # Architecture
    "flat surface": 20,
    "outdoor area": 20,
    "part of a wall that is set back": 20,
    "plaster cast, mold": 20,
    # General (high-frequency / cross-domain)
    "Idiomatic expressions": 21,
    "Collocation": 21,
    "Colours": 21,
    "Dimensions": 21,
    "a high seat or position": 21,
    "ability to act": 21,
    "appropriate": 21,
    "be or become open": 21,
    "come after somebody/something": 21,
    "course of action": 21,
    "darling": 21,
    "look at something": 21,
    "pour slowly": 21,
    "reason": 21,
    "reduce the sound of something": 21,
    "repeat": 21,
    "run down, untrustworthy": 21,
    "say or suggest something (e.g. doubt)": 21,
    "sound": 21,
    "the cause of": 21,
    "to base on something": 21,
}

# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

@dataclass
class Record:
    word: str
    pos: str
    cefr: str
    notes: list[str] = field(default_factory=list)
    domain: Optional[int] = None


# ---------------------------------------------------------------------------
# Step 1 — Parse CSVs
# ---------------------------------------------------------------------------

def parse_csvs() -> list[Record]:
    records: dict[tuple[str, str], Record] = {}

    with open(A1B2_CSV, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            word = row["headword"].strip()
            pos  = row["pos"].strip()
            cefr = row["CEFR"].strip()
            notes = [
                row.get("CoreInventory 1", "").strip(),
                row.get("CoreInventory 2", "").strip(),
                row.get("Threshold", "").strip(),
            ]
            notes = [n for n in notes if n]
            key = (word, pos)
            if key not in records or CEFR_ORDER.get(cefr, 0) > CEFR_ORDER.get(records[key].cefr, 0):
                records[key] = Record(word=word, pos=pos, cefr=cefr, notes=notes)

    with open(C1C2_CSV, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            word = row["headword"].strip()
            pos  = row["pos"].strip()
            cefr = row["CEFR"].strip()
            note = row.get("notes", "").strip()
            notes = [note] if note else []
            key = (word, pos)
            if key not in records or CEFR_ORDER.get(cefr, 0) > CEFR_ORDER.get(records[key].cefr, 0):
                records[key] = Record(word=word, pos=pos, cefr=cefr, notes=notes)

    result = list(records.values())
    print(f"Parsed {len(result)} unique word+pos records")
    return result


# ---------------------------------------------------------------------------
# Step 2 — Rule-based note → domain
# ---------------------------------------------------------------------------

def apply_rule_mapping(records: list[Record]) -> None:
    resolved = 0
    for rec in records:
        for note in rec.notes:
            if note in NOTE_TO_DOMAIN:
                rec.domain = NOTE_TO_DOMAIN[note]
                resolved += 1
                break
    unresolved = sum(1 for r in records if r.domain is None)
    print(f"Rule-based: resolved {resolved}, still unresolved {unresolved}")


# ---------------------------------------------------------------------------
# Step 3 — OpenAI API for unresolved words
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = """You are a vocabulary classifier. Given a list of English words with their part-of-speech tags, assign each word a domain number.

Use number 21 (General) for very high-frequency, cross-domain words: articles, conjunctions, prepositions, basic pronouns, basic verbs (be/have/go/make/get/come/take), basic adjectives (big/small/good/bad/new/old), numbers, basic adverbs.

Domains:
1=Science, 2=Technology, 3=Health, 4=Psychology, 5=Education,
6=Environment, 7=History, 8=Business, 9=Economics, 10=Sociology,
11=Law, 12=Politics, 13=Crime, 14=Culture, 15=Art,
16=Media, 17=Transportation, 18=Sports, 19=Travel, 20=Architecture, 21=General

Return ONLY a JSON array in the same order as the input:
[{"word": "...", "pos": "...", "domain": <integer>}, ...]"""


def classify_with_openai(records: list[Record], client: OpenAI) -> None:
    unresolved = [r for r in records if r.domain is None]
    print(f"Sending {len(unresolved)} words to OpenAI in batches of {BATCH_SIZE}...")

    for batch_start in range(0, len(unresolved), BATCH_SIZE):
        batch = unresolved[batch_start : batch_start + BATCH_SIZE]
        payload = [{"word": r.word, "pos": r.pos} for r in batch]

        result = None
        for attempt in range(3):
            try:
                response = client.chat.completions.create(
                    model="gpt-4o-mini",
                    messages=[
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": json.dumps(payload)},
                    ],
                    temperature=0,
                )
                raw = response.choices[0].message.content.strip()
                # Strip markdown code fences if present
                if raw.startswith("```"):
                    raw = raw.split("```")[1]
                    if raw.startswith("json"):
                        raw = raw[4:]
                result = json.loads(raw)
                break
            except Exception as e:
                print(f"  Attempt {attempt+1} failed for batch {batch_start}: {e}")
                time.sleep(2 ** attempt)

        if result is None:
            print(f"  Batch {batch_start} failed after 3 attempts — defaulting to 21")
            for rec in batch:
                if rec.domain is None:
                    rec.domain = 21
            continue

        for rec, item in zip(batch, result):
            domain = item.get("domain")
            if isinstance(domain, int) and 1 <= domain <= 21:
                rec.domain = domain
            else:
                print(f"  Invalid domain {domain!r} for '{rec.word}' — defaulting to 21")
                rec.domain = 21

        done = batch_start + len(batch)
        print(f"  Classified {done}/{len(unresolved)}")
        # Brief pause to stay within rate limits
        if done < len(unresolved):
            time.sleep(0.3)

    # Final fallback
    for rec in records:
        if rec.domain is None:
            print(f"  WARNING: '{rec.word}' still unresolved — defaulting to 21")
            rec.domain = 21


# ---------------------------------------------------------------------------
# Step 4 — Write SQLite database
# ---------------------------------------------------------------------------

def write_to_sqlite(records: list[Record]) -> None:
    if DB_PATH.exists():
        DB_PATH.unlink()

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    cur.executescript("""
        CREATE TABLE words (
            id      INTEGER PRIMARY KEY AUTOINCREMENT,
            word    TEXT    NOT NULL,
            pos     TEXT    NOT NULL,
            cefr    TEXT    NOT NULL,
            domain  INTEGER NOT NULL,
            weight  INTEGER NOT NULL DEFAULT 1
        );
        CREATE INDEX idx_cefr   ON words(cefr);
        CREATE INDEX idx_domain ON words(domain);
    """)

    cur.executemany(
        "INSERT INTO words (word, pos, cefr, domain, weight) VALUES (?, ?, ?, ?, 1)",
        [(r.word, r.pos, r.cefr, r.domain) for r in records],
    )

    conn.commit()

    # Verification
    total = cur.execute("SELECT COUNT(*) FROM words").fetchone()[0]
    print(f"\nDatabase written: {total} rows -> {DB_PATH}")
    print("\nCEFR distribution:")
    for row in cur.execute("SELECT cefr, COUNT(*) FROM words GROUP BY cefr ORDER BY cefr"):
        print(f"  {row[0]}: {row[1]}")
    print("\nDomain distribution:")
    for row in cur.execute("SELECT domain, COUNT(*) FROM words GROUP BY domain ORDER BY domain"):
        print(f"  {row[0]:>2} ({DOMAIN_NAMES.get(row[0], '?'):20}): {row[1]}")
    null_count = cur.execute("SELECT COUNT(*) FROM words WHERE domain IS NULL OR domain = 0").fetchone()[0]
    print(f"\nNull/zero domains: {null_count}")
    weights = [r[0] for r in cur.execute("SELECT DISTINCT weight FROM words").fetchall()]
    print(f"Distinct weights:  {weights}")

    conn.close()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def load_env() -> None:
    env_path = BASE_DIR / ".env"
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


def main() -> None:
    load_env()
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY not set — add it to .env")

    client = OpenAI(api_key=api_key)

    records = parse_csvs()
    apply_rule_mapping(records)
    classify_with_openai(records, client)
    write_to_sqlite(records)


if __name__ == "__main__":
    main()
