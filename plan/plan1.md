# Plan 1: IELTS Reading Passage Generator Agent

## Overview

Build an agent that generates IELTS Academic Reading passages using the GPT API.
Each run picks a random topic; grammar level, vocabulary level, and word count are set by the user.

---

## Step 1: Create `gram-vocab-scale.json`

Convert `CEFR-SCALE.md` into a structured JSON file the agent can load at runtime.

**Source data (CEFR-SCALE.md):**
- 5 target reader levels: `B1+`, `B2-`, `B2`, `B2+`, `C1`
- Two distribution tables: `grammar` and `vocabulary`
- Each table shows % of A1-A2 / B1 / B2 / C1 / C2 words at each level

**Target structure:**

Grammar and vocabulary are separated into independent top-level keys so each
can be chosen at a different level (e.g. lv3 grammar + lv2 vocabulary).

```json
{
  "levels": {
    "lv1": "B1+",
    "lv2": "B2-",
    "lv3": "B2",
    "lv4": "B2+",
    "lv5": "C1"
  },
  "grammar": {
    "lv1": { "A1-A2": 25, "B1": 45, "B2": 25, "C1": 5,  "C2": 0 },
    "lv2": { "A1-A2": 20, "B1": 45, "B2": 30, "C1": 5,  "C2": 0 },
    "lv3": { "A1-A2": 12, "B1": 30, "B2": 43, "C1": 15, "C2": 0 },
    "lv4": { "A1-A2": 10, "B1": 25, "B2": 45, "C1": 20, "C2": 2 },
    "lv5": { "A1-A2": 5,  "B1": 20, "B2": 40, "C1": 30, "C2": 5 }
  },
  "vocabulary": {
    "lv1": { "A1-A2": 30, "B1": 40, "B2": 25, "C1": 5,  "C2": 0 },
    "lv2": { "A1-A2": 20, "B1": 40, "B2": 30, "C1": 10, "C2": 0 },
    "lv3": { "A1-A2": 18, "B1": 32, "B2": 33, "C1": 16, "C2": 1 },
    "lv4": { "A1-A2": 15, "B1": 30, "B2": 35, "C1": 20, "C2": 1 },
    "lv5": { "A1-A2": 5,  "B1": 15, "B2": 35, "C1": 35, "C2": 10 }
  }
}
```

**Output file:** `gram-vocab-scale.json`

---

## Step 2: Define Word Length

Word count is set via the `WORD_COUNT` variable at the top of the script.
The user sets it manually before each run. No range table needed.

---

## Step 3: Build the Agent Script (`generate_passage.py`)

### 3.1 Load resources

- Load `subdomains.json` → domain + subdomain pool
- Load `gram-vocab-scale.json` → CEFR scale data
- Load `OPENAI_API_KEY` from `.env`

### 3.2 Selection

Three variables are defined at the top of the script for the user to set manually:

```python
GRAMMAR_LEVEL    = "lv3"   # choose: lv1 | lv2 | lv3 | lv4 | lv5
VOCABULARY_LEVEL = "lv3"   # choose: lv1 | lv2 | lv3 | lv4 | lv5
WORD_COUNT       = 320     # target word count for the passage
```

- Topic (domain + subdomain) is still picked **randomly** from `subdomains.json`
- Grammar and vocabulary levels are taken from the variables above
- Word count is taken directly from `WORD_COUNT`

### 3.3 Build the prompt

Fill in the template from `prompt.md`:

```
Write a reading passage.

Topic: {subdomain} ({domain})

Grammar level: {grammar_level} ({grammar_cefr})
Vocabulary level: {vocabulary_level} ({vocabulary_cefr})

Vocabulary distribution:
- A1-A2: {x}%, B1: {x}%, B2: {x}%, C1: {x}%, C2: {x}%

Grammar distribution:
- A1-A2: {x}%, B1: {x}%, B2: {x}%, C1: {x}%, C2: {x}%

Length: {word_count} words

Style: IELTS Academic Reading

Paragraphs: A–H

Output only the article.
```

### 3.4 Call GPT API

- Model: `gpt-4o`
- Load key from `.env`
- Single chat completion call (no streaming needed)

### 3.5 Save output

Save the passage to a file:
- Filename: `passages/{grammar_level}_{vocabulary_level}_{domain}_{subdomain}.txt`
  - Spaces replaced with underscores, lowercased
- Also print to terminal

---

## Step 4: Test

Run the script several times and verify:
- [ ] Each run picks a different topic (levels are fixed by the user)
- [ ] Word count is approximately correct
- [ ] Passage has paragraphs A–H
- [ ] Style matches IELTS Academic Reading

---

## File Summary

| File | Role |
|------|------|
| `CEFR-SCALE.md` | Source CEFR data (human-readable) |
| `gram-vocab-scale.json` | CEFR data for the agent (machine-readable) |
| `subdomains.json` | Topic pool |
| `.env` | OpenAI API key |
| `generate_passage.py` | Main agent script |
| `passages/` | Output folder for generated passages |
