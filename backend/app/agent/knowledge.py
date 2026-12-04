"""Small deterministic lexical retrieval over the curated local FAQ."""
from dataclasses import dataclass
from pathlib import Path
import re

FAQ_PATH = Path(__file__).resolve().parents[3] / "knowledge" / "business_faq.md"
STOP_WORDS = {
    "a", "an", "and", "are", "can", "could", "do", "does", "for", "how", "i", "is", "it", "me", "of", "on", "the",
    "to", "what", "when", "where", "which", "who", "with", "would", "you", "your", "there", "this", "that", "any",
    "please", "have", "my", "we", "us", "in", "at", "be", "tell", "about", "much", "many", "get", "want", "need",
    "kya", "hai", "ka", "ki", "ke", "mujhe", "batao", "aap", "se", "offer", "provide", "give", "make",
}
# Small synonym map so "when do you open" reaches the hours section. Hinglish entries are a
# lightweight convenience, not full multilingual understanding.
SYNONYMS = {
    "open": "hour", "opening": "hour", "close": "hour", "closing": "hour", "timing": "hour", "time": "hour",
    "kab": "hour", "khula": "hour", "khulta": "hour", "samay": "hour",
    "cost": "price", "fee": "price", "charge": "price", "rate": "price", "kitna": "price",
    "kimat": "price", "daam": "price", "paise": "price",
    "located": "address", "location": "address", "kahan": "address",
}
MIN_OVERLAP = 2
MIN_COVERAGE = 0.5


@dataclass(frozen=True)
class KnowledgeResult:
    source_id: str
    content: str
    score: int


def _stem(token: str) -> str:
    if token in SYNONYMS:
        return SYNONYMS[token]
    if token.endswith("ing") and len(token) > 5:
        token = token[:-3]
    elif token.endswith("s") and not token.endswith("ss") and len(token) > 3:
        token = token[:-1]
    return SYNONYMS.get(token, token)


def _tokens(value: str) -> set[str]:
    return {_stem(token) for token in re.findall(r"[a-z0-9]+", value.lower()) if token not in STOP_WORDS}


def _chunks() -> list[tuple[str, str]]:
    document = FAQ_PATH.read_text(encoding="utf-8")
    sections = re.split(r"^##\s+", document, flags=re.MULTILINE)
    chunks = []
    for index, section in enumerate(sections):
        clean = section.strip()
        if not clean:
            continue
        heading, _, body = clean.partition("\n")
        source_id = "overview" if index == 0 else re.sub(r"[^a-z0-9]+", "-", heading.lower()).strip("-")
        chunks.append((source_id, f"{heading}\n{body}".strip()))
    return chunks


def search_knowledge_base(query: str, limit: int = 2) -> list[KnowledgeResult]:
    query_tokens = _tokens(query)
    ranked = []
    if not query_tokens:
        return ranked
    for source_id, content in _chunks():
        heading = content.splitlines()[0] if content else ""
        overlap = len(query_tokens & _tokens(content))
        heading_bonus = 1 if (source_id != "overview" and (query_tokens & _tokens(heading))) else 0
        # One stray shared word (for example "studio" or "repair") must not ground an answer.
        # Require real overlap, unless the whole question is a single keyword such as "hours".
        enough_overlap = overlap >= MIN_OVERLAP or (len(query_tokens) == 1 and overlap == 1)
        if enough_overlap and overlap / len(query_tokens) >= MIN_COVERAGE:
            ranked.append(KnowledgeResult(source_id=source_id, content=content, score=overlap + heading_bonus))
    return sorted(ranked, key=lambda item: item.score, reverse=True)[:limit]


def grounded_answer(query: str) -> dict | None:
    results = search_knowledge_base(query, limit=1)
    if not results:
        return None
    result = results[0]
    return {
        "answer": f"According to the SVARA Service Studio FAQ: {result.content}",
        "sources": [{"id": result.source_id, "score": result.score}],
    }
