import json
import random
import re
import sqlite3
from pathlib import Path

from dotenv import load_dotenv
from nltk.stem import WordNetLemmatizer
from openai import OpenAI

_lemmatizer = WordNetLemmatizer()

def lemmatize(word: str) -> str:
    """Return the base/dictionary form of a word (tries v → n → a → r)."""
    for pos in ("v", "n", "a", "r"):
        lemma = _lemmatizer.lemmatize(word, pos)
        if lemma != word:
            return lemma
    return word

# ── User settings ──────────────────────────────────────────────────────────────
GRAMMAR_LEVEL    = "lv5"   # lv1 | lv2 | lv3 | lv4 | lv5
VOCABULARY_LEVEL = "lv5"   # lv1 | lv2 | lv3 | lv4 | lv5
WORD_COUNT       = 500     # target word count
# ──────────────────────────────────────────────────────────────────────────────

BASE = Path(__file__).parent
load_dotenv(BASE / ".env")
client = OpenAI()

DOMAIN_MAP = {
    "Science": 1, "Technology": 2, "Health": 3, "Psychology": 4,
    "Education": 5, "Environment": 6, "History": 7, "Business": 8,
    "Economics": 9, "Sociology": 10, "Law": 11, "Politics": 12,
    "Crime": 13, "Culture": 14, "Art": 15, "Media": 16,
    "Transportation": 17, "Sports": 18, "Travel": 19, "Architecture": 20,
}

CEFR_BUCKETS = {
    "A1-A2": ["A1", "A2"],
    "B1":    ["B1"],
    "B2":    ["B2"],
    "C1":    ["C1"],
    "C2":    ["C2"],
}


# ── Helpers ────────────────────────────────────────────────────────────────────

def load_json(path: Path) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def fmt_dist(dist: dict) -> str:
    return ", ".join(f"{k}: {v}%" for k, v in dist.items())


def bucket_counts(dist: dict, n: int) -> dict:
    """Largest-remainder allocation of n items across percentage buckets."""
    raw = {k: v / 100 * n for k, v in dist.items()}
    floored = {k: int(v) for k, v in raw.items()}
    remainder = n - sum(floored.values())
    by_frac = sorted(raw, key=lambda k: raw[k] - floored[k], reverse=True)
    for k in by_frac[:remainder]:
        floored[k] += 1
    return floored


def weighted_sample(rows: list, k: int) -> list:
    """Sample up to k rows without replacement, weighted by the last column.
    Returns fewer than k items if the pool is smaller — never pads or errors."""
    if not rows:
        return []
    k = min(k, len(rows))
    pool = list(rows)
    selected = []
    for _ in range(k):
        weights = [r[-1] if r[-1] > 0 else 1 for r in pool]
        idx = random.choices(range(len(pool)), weights=weights)[0]
        selected.append(pool.pop(idx))
    return selected


# ── Sampling ───────────────────────────────────────────────────────────────────

def sample_words(conn: sqlite3.Connection, domain_id: int, vocab_dist: dict, n: int = 10) -> list[dict]:
    """Sample n words from domain_id proportionally by CEFR distribution and weight."""
    counts = bucket_counts(vocab_dist, n)
    sampled = []
    for bucket, count in counts.items():
        if count == 0:
            continue
        levels = CEFR_BUCKETS[bucket]
        ph = ",".join("?" * len(levels))
        rows = conn.execute(
            f"SELECT id, word, pos, cefr, weight FROM words WHERE domain=? AND cefr IN ({ph})",
            [domain_id, *levels],
        ).fetchall()
        sampled.extend(weighted_sample(rows, count))
    return [{"id": r[0], "word": r[1], "pos": r[2], "cefr": r[3]} for r in sampled]


def sample_general_words(conn: sqlite3.Connection, vocab_dist: dict, n: int = 10) -> list[dict]:
    """Sample n general-domain words (domain=21) by CEFR distribution and weight."""
    return sample_words(conn, 21, vocab_dist, n)


def sample_grammars(conn: sqlite3.Connection, grammar_dist: dict, n: int = 5) -> list[dict]:
    """Sample n grammar items proportionally by CEFR distribution and weight."""
    counts = bucket_counts(grammar_dist, n)
    sampled = []
    for bucket, count in counts.items():
        if count == 0:
            continue
        levels = CEFR_BUCKETS[bucket]
        ph = ",".join("?" * len(levels))
        rows = conn.execute(
            f"SELECT id, grammar, level, category, weight FROM grammar WHERE level IN ({ph})",
            levels,
        ).fetchall()
        sampled.extend(weighted_sample(rows, count))
    return [{"id": r[0], "grammar": r[1], "level": r[2], "category": r[3]} for r in sampled]


# ── Topic creation ─────────────────────────────────────────────────────────────

def create_topic(domain_name: str, word_rows: list[dict]) -> tuple[str, list[int]]:
    """Ask the API to pick a topic and select suitable words. Returns (topic, word_ids)."""
    word_list = "\n".join(
        f"  id={w['id']}  {w['word']} ({w['pos']}, {w['cefr']})"
        for w in word_rows
    )
    prompt = f"""You are an IELTS content creator.

Domain: {domain_name}
Candidate words:
{word_list}

Tasks:
1. Choose a specific topic within the {domain_name} domain suitable for an IELTS Academic Reading passage.
2. Select at least 10 words from the candidate list that naturally fit this topic.

Return ONLY valid JSON:
{{"topic": "<specific topic>", "word_ids": [<id>, ...]}}"""

    response = client.chat.completions.create(
        model="gpt-4o",
        messages=[
            {"role": "system", "content": "You are an expert IELTS content creator. Return only valid JSON."},
            {"role": "user", "content": prompt},
        ],
        response_format={"type": "json_object"},
        temperature=0.7,
    )
    data = json.loads(response.choices[0].message.content)
    return data["topic"], [int(i) for i in data["word_ids"]]


# ── Generation ─────────────────────────────────────────────────────────────────

def build_generate_prompt(
    domain: str,
    topic: str,
    grammar_level: str,
    vocabulary_level: str,
    grammar_cefr: str,
    vocabulary_cefr: str,
    grammar_dist: dict,
    vocab_dist: dict,
    word_count: int,
    reading_profile: dict,
    selected_words: list[dict],
    candidate_grammars: list[dict],
) -> str:
    word_list = "\n".join(
        f"  {w['word']} ({w['pos']}, {w['cefr']})"
        for w in selected_words
    )
    grammar_list = "\n".join(
        f"  id={g['id']}  [{g['level']}] {g['grammar']}  ({g['category']})"
        for g in candidate_grammars
    )
    return f"""Write an IELTS Academic Reading passage.

Topic: {topic} ({domain})

Grammar level: {grammar_level} ({grammar_cefr})
Vocabulary level: {vocabulary_level} ({vocabulary_cefr})

Vocabulary distribution: {fmt_dist(vocab_dist)}
Grammar distribution: {fmt_dist(grammar_dist)}

Reading profile:
- Conceptual complexity: {reading_profile["conceptual_complexity"]}
- Inferential load: {reading_profile["inferential_load"]}
- Information density: {reading_profile["information_density"]}
- Argument structure: {reading_profile["argument_structure"]}

Use these words naturally in the passage:
{word_list}

Candidate grammar structures — select 1 or 2 that best suit the topic:
{grammar_list}

Length: {word_count} words
Style: IELTS Academic Reading
Paragraphs: A-H.

Return ONLY valid JSON:
{{"passage": "<passage text>", "grammar_ids": [<id>, ...]}}"""


def generate_with_grammar(prompt: str) -> tuple[str, list[int]]:
    response = client.chat.completions.create(
        model="gpt-4o",
        messages=[
            {"role": "system", "content": "You are an expert IELTS reading passage writer. Return only valid JSON."},
            {"role": "user", "content": prompt},
        ],
        response_format={"type": "json_object"},
        temperature=0.7,
    )
    data = json.loads(response.choices[0].message.content)
    return data["passage"].strip(), [int(i) for i in data["grammar_ids"]]


# ── Evaluate / Regenerate ─────────────────────────────────────────────────────

def _strip_json_instruction(prompt: str) -> str:
    """Remove the trailing JSON format instruction from the generate prompt."""
    cut = prompt.find("\nReturn ONLY valid JSON:")
    return prompt[:cut].rstrip() if cut != -1 else prompt


def evaluate(prompt: str, passage: str, reading_profile: dict) -> str:
    eval_prompt = f"""You are an IELTS reading passage evaluator.

Below is the original prompt and the generated passage. Evaluate how well the passage meets the prompt requirements, then provide specific guidance to improve it.

--- ORIGINAL PROMPT ---
{_strip_json_instruction(prompt)}

--- GENERATED PASSAGE ---
{passage}

Evaluate on:
1. CEFR grammar and vocabulary level accuracy
2. Word count
3. IELTS Academic Reading style and structure
4. Topic relevance and depth
5. Reading profile alignment:
   - Conceptual complexity: {reading_profile["conceptual_complexity"]}
   - Inferential load: {reading_profile["inferential_load"]}
   - Information density: {reading_profile["information_density"]}
   - Argument structure: {reading_profile["argument_structure"]}

End with a clear list of improvements the rewriter should make."""
    response = client.chat.completions.create(
        model="gpt-4o",
        messages=[
            {"role": "system", "content": "You are an expert IELTS passage evaluator."},
            {"role": "user", "content": eval_prompt},
        ],
        temperature=0.3,
    )
    return response.choices[0].message.content.strip()


def regenerate(passage: str, evaluation: str, prompt: str) -> str:
    regen_prompt = f"""You are an expert IELTS reading passage writer.

Rewrite the passage below by applying all the improvements listed in the evaluation. The rewritten passage must fully satisfy the original prompt requirements.

--- ORIGINAL PROMPT ---
{_strip_json_instruction(prompt)}

--- EVALUATION AND GUIDANCE ---
{evaluation}

--- ORIGINAL PASSAGE ---
{passage}

Output only the rewritten passage."""
    response = client.chat.completions.create(
        model="gpt-4o",
        messages=[
            {"role": "system", "content": "You are an expert IELTS reading passage writer."},
            {"role": "user", "content": regen_prompt},
        ],
        temperature=0.7,
    )
    return response.choices[0].message.content.strip()


# ── Weight decay ───────────────────────────────────────────────────────────────

DECAY_RATE = 0.8


def find_passage_word_ids(conn: sqlite3.Connection, passage: str) -> list[int]:
    """Return IDs of every words.db entry that appears in the passage.
    Checks both inflected tokens and their lemmas; handles multi-word entries."""
    normalized = passage.lower()
    raw_tokens = set(re.sub(r"[^a-z\s]", "", normalized).split())

    # include lemma variants so 'abilities' matches 'ability' in the DB
    all_forms = raw_tokens | {lemmatize(t) for t in raw_tokens}

    ids = []
    if all_forms:
        ph = ",".join("?" * len(all_forms))
        rows = conn.execute(
            f"SELECT id FROM words WHERE word IN ({ph})", list(all_forms)
        ).fetchall()
        ids = [r[0] for r in rows]

    multi = conn.execute("SELECT id, word FROM words WHERE word LIKE '% %'").fetchall()
    for wid, phrase in multi:
        if phrase.lower() in normalized:
            ids.append(wid)

    return list(set(ids))


def _classify_new_words(words: list[str]) -> list[dict]:
    """Call API to classify unknown words. Returns list of {word, pos, cefr, domain}."""
    prompt = f"""Classify each English word below. Provide pos, CEFR level, and domain number.

pos options: noun, verb, adjective, adverb, determiner, preposition, conjunction, pronoun, other
cefr options: A1, A2, B1, B2, C1, C2
domain: 1=Science 2=Technology 3=Health 4=Psychology 5=Education 6=Environment 7=History
        8=Business 9=Economics 10=Sociology 11=Law 12=Politics 13=Crime 14=Culture 15=Art
        16=Media 17=Transportation 18=Sports 19=Travel 20=Architecture 21=General

Use domain 21 for common words (articles, conjunctions, basic verbs, prepositions, pronouns).

Return ONLY valid JSON:
{{"words": [{{"word": "...", "pos": "...", "cefr": "...", "domain": <int>}}, ...]}}

Words: {json.dumps(words)}"""

    response = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {"role": "system", "content": "You are a vocabulary classifier. Return only valid JSON."},
            {"role": "user", "content": prompt},
        ],
        response_format={"type": "json_object"},
        temperature=0.0,
    )
    return json.loads(response.choices[0].message.content).get("words", [])


def insert_new_words(conn: sqlite3.Connection, passage: str) -> list[int]:
    """Find lemmatized words from passage not yet in DB, classify via API, insert them."""
    normalized = re.sub(r"[^a-z\s]", "", passage.lower())
    tokens = {t for t in normalized.split() if len(t) >= 2}
    if not tokens:
        return []

    # work with base forms only
    lemmas = {lemmatize(t) for t in tokens}
    all_forms = tokens | lemmas

    ph = ",".join("?" * len(all_forms))
    existing = {r[0] for r in conn.execute(
        f"SELECT word FROM words WHERE word IN ({ph})", list(all_forms)
    ).fetchall()}

    new_words = sorted(lemmas - existing)
    if not new_words:
        print("New words     : none")
        return []

    print(f"New words     : {new_words}")
    classified = _classify_new_words(new_words)

    new_ids = []
    for item in classified:
        cursor = conn.execute(
            "INSERT INTO words (word, pos, cefr, domain, weight) VALUES (?,?,?,?,?)",
            (item["word"], item["pos"], item["cefr"], int(item["domain"]), 1.0),
        )
        new_ids.append(cursor.lastrowid)

    return new_ids


def decay_weights(
    words_conn: sqlite3.Connection,
    grammar_conn: sqlite3.Connection,
    word_ids: list[int],
    grammar_ids: list[int],
) -> None:
    """Multiply each used word/grammar weight by DECAY_RATE (float)."""
    for wid in word_ids:
        words_conn.execute(
            "UPDATE words SET weight = weight * ? WHERE id = ?", (DECAY_RATE, wid)
        )
    for gid in grammar_ids:
        grammar_conn.execute(
            "UPDATE grammar SET weight = weight * ? WHERE id = ?", (DECAY_RATE, gid)
        )


# ── Save ───────────────────────────────────────────────────────────────────────

def save(passage: str, grammar_level: str, vocabulary_level: str, domain: str, topic: str) -> Path:
    output_dir = BASE / "passages"
    output_dir.mkdir(exist_ok=True)
    slug = re.sub(r"\s+", "_", f"{grammar_level}_{vocabulary_level}_{domain}_{topic}").lower()
    slug = re.sub(r"[^\w_]", "", slug)
    path = output_dir / f"{slug}.txt"
    path.write_text(passage, encoding="utf-8")
    return path


# ── Main ───────────────────────────────────────────────────────────────────────

def main() -> None:
    scale      = load_json(BASE / "gram-vocab-scale.json")
    subdomains = load_json(BASE / "subdomains.json")

    vocab_dist      = scale["vocabulary"][VOCABULARY_LEVEL]
    grammar_dist    = scale["grammar"][GRAMMAR_LEVEL]
    grammar_cefr    = scale["levels"][GRAMMAR_LEVEL]
    vocabulary_cefr = scale["levels"][VOCABULARY_LEVEL]
    reading_profile = scale["reading_profile"][VOCABULARY_LEVEL]

    words_conn   = sqlite3.connect(BASE / "words.db")
    grammar_conn = sqlite3.connect(BASE / "grammar.db")

    try:
        # 1. Pick domain
        domain_name = random.choice(list(subdomains.keys()))
        domain_id   = DOMAIN_MAP[domain_name]
        print(f"Domain     : {domain_name} (id={domain_id})")

        # 2. Sample candidate words (10 domain-specific + 10 general)
        domain_words    = sample_words(words_conn, domain_id, vocab_dist, n=10)
        general_words   = sample_general_words(words_conn, vocab_dist, n=10)
        candidate_words = domain_words + general_words
        print(f"Candidates : {len(candidate_words)} words ({len(domain_words)} domain + {len(general_words)} general)")

        # 3. Ask API to choose topic and select suitable words
        print("Creating topic...")
        topic, word_ids = create_topic(domain_name, candidate_words)
        selected_words  = [w for w in candidate_words if w["id"] in set(word_ids)]
        print(f"Topic      : {topic}")
        print(f"Words      : {len(selected_words)} selected  ids={word_ids}")

        # 4. Sample 5 candidate grammar items
        candidate_grammars = sample_grammars(grammar_conn, grammar_dist, n=5)
        print(f"Grammars   : {[g['grammar'] for g in candidate_grammars]}")

        # 5. Generate passage + select grammars
        prompt = build_generate_prompt(
            domain_name, topic,
            GRAMMAR_LEVEL, VOCABULARY_LEVEL,
            grammar_cefr, vocabulary_cefr,
            grammar_dist, vocab_dist,
            WORD_COUNT, reading_profile,
            selected_words, candidate_grammars,
        )
        print("\nGenerating...\n")
        passage, grammar_ids = generate_with_grammar(prompt)
        print(f"Grammar IDs selected: {grammar_ids}")
        print("-- Draft " + "-" * 63)
        print(passage)

        # 6. Evaluate
        print("\nEvaluating...\n")
        evaluation = evaluate(prompt, passage, reading_profile)
        print("-- Evaluation " + "-" * 58)
        print(evaluation)

        # 7. Regenerate
        print("\nRegenerating...\n")
        final_passage = regenerate(passage, evaluation, prompt)
        print("-- Final Passage " + "-" * 55)
        print(final_passage)

        # 8. Insert unknown words, then decay all passage words + selected grammars
        new_word_ids      = insert_new_words(words_conn, final_passage)
        passage_word_ids  = find_passage_word_ids(words_conn, final_passage)
        all_word_ids      = list(set(passage_word_ids + new_word_ids))
        decay_weights(words_conn, grammar_conn, all_word_ids, grammar_ids)
        words_conn.commit()
        grammar_conn.commit()
        print(f"\nWeight decay applied: {len(all_word_ids)} words ({len(new_word_ids)} new), {len(grammar_ids)} grammars")

        # 9. Save
        path = save(final_passage, GRAMMAR_LEVEL, VOCABULARY_LEVEL, domain_name, topic)
        print(f"Saved -> {path}")

    finally:
        words_conn.close()
        grammar_conn.close()


if __name__ == "__main__":
    main()
