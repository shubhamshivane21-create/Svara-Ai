"""Small deterministic lexical retrieval over the curated local FAQ."""
from dataclasses import dataclass
from pathlib import Path
import re

FAQ_PATH = Path(__file__).resolve().parents[3] / "knowledge" / "business_faq.md"
STOP_WORDS = {"a", "an", "and", "are", "can", "do", "for", "how", "i", "is", "it",
              "me", "of", "on", "the", "to", "what", "when", "where", "with", "you"}


@dataclass(frozen=True)
class KnowledgeResult:
    source_id: str
    content: str
    score: int


def _tokens(value: str) -> set[str]:
    return {token for token in re.findall(r"[a-z0-9]+", value.lower()) if token not in STOP_WORDS}


def _chunks() -> list[tuple[str, str]]:
    document = FAQ_PATH.read_text(encoding="utf-8")
    sections = re.split(r"^##\s+", document, flags=re.MULTILINE)
    chunks = []
    for section in sections:
        clean = section.strip()
        if not clean:
            continue
        heading, _, body = clean.partition("\n")
        chunks.append((heading.lower().replace(" ", "-"), f"{heading}\n{body}".strip()))
    return chunks


def search_knowledge_base(query: str, limit: int = 2) -> list[KnowledgeResult]:
    query_tokens = _tokens(query)
    ranked = []
    for source_id, content in _chunks():
        score = len(query_tokens & _tokens(content))
        if score:
            ranked.append(KnowledgeResult(source_id=source_id, content=content, score=score))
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
