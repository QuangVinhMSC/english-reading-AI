import json
import re
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv(Path(__file__).parent / ".env")

client = OpenAI()

DOMAINS = [
    "Science", "Technology", "Health", "Psychology", "Education",
    "Environment", "History", "Business", "Economics", "Sociology",
    "Law", "Politics", "Crime", "Culture", "Art",
    "Media", "Transportation", "Sports", "Travel", "Architecture",
]

SYSTEM_PROMPT = "You are a curriculum designer."


def build_prompt(domain: str) -> str:
    return f"""Generate 30 subdomains for the domain "{domain}".

Requirements:

- Suitable for CEFR B1-C1 reading materials
- Avoid overlap
- Avoid highly technical academic topics
- Suitable for general educated adults

Output as JSON only, no explanation:
{{
  "{domain}": [
    "subdomain1",
    "subdomain2"
  ]
}}"""


def extract_subdomains(text: str, domain: str) -> list[str]:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\n?", "", text)
        text = re.sub(r"\n?```$", "", text)
    data = json.loads(text.strip())
    return data[domain]


def generate(domain: str) -> list[str]:
    response = client.chat.completions.create(
        model="gpt-4o",
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": build_prompt(domain)},
        ],
        temperature=0.7,
    )
    text = response.choices[0].message.content
    return extract_subdomains(text, domain)


def main() -> None:
    result: dict[str, list[str]] = {}

    for domain in DOMAINS:
        print(f"Generating: {domain}...")
        subdomains = generate(domain)
        result[domain] = subdomains
        print(f"  {len(subdomains)} subdomains")

    output = Path(__file__).parent / "subdomains.json"
    with open(output, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)

    print(f"\nSaved {len(result)} domains -> {output}")


if __name__ == "__main__":
    main()
