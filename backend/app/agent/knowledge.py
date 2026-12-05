"""Small deterministic lexical retrieval over the curated local FAQ."""
from dataclasses import dataclass
from pathlib import Path
import re

# Runtime knowledge must live inside the backend service. Vercel services are
# built independently, so repository-root assets are not guaranteed to be in
# the deployed FastAPI function bundle.
KNOWLEDGE_DIR = Path(__file__).resolve().parents[2] / "knowledge"
FAQ_PATH = KNOWLEDGE_DIR / "business_faq.md"
UPLOADS_DIR = KNOWLEDGE_DIR / "uploads"
STOP_WORDS = {
    "a", "an", "and", "are", "can", "could", "do", "does", "for", "how", "i", "is", "it", "me", "of", "on", "the",
    "to", "what", "when", "where", "which", "who", "with", "would", "you", "your", "there", "this", "that", "any",
    "please", "have", "my", "we", "us", "in", "at", "be", "tell", "about", "much", "many", "get", "want", "need",
    "kya", "hai", "ka", "ki", "ke", "mujhe", "batao", "aap", "se", "offer", "provide", "give", "make",
}
# Small synonym map so "when do you open" reaches the hours section. Hinglish entries are a
# lightweight convenience, not full multilingual understanding.
SYNONYMS = {
    "open": "hour", "opening": "hour", "close": "hour", "closed": "hour", "closing": "hour", "timing": "hour", "time": "hour",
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


def _chunks_from_text(document: str, prefix: str = "") -> list[tuple[str, str]]:
    sections = re.split(r"^##\s+", document, flags=re.MULTILINE)
    chunks = []
    for index, section in enumerate(sections):
        clean = section.strip()
        if not clean:
            continue
        heading, _, body = clean.partition("\n")
        base_id = "overview" if index == 0 else re.sub(r"[^a-z0-9]+", "-", heading.lower()).strip("-")
        source_id = f"{prefix}:{base_id}" if prefix else base_id
        chunks.append((source_id, f"{heading}\n{body}".strip()))
    return chunks


def _chunks() -> list[tuple[str, str]]:
    chunks = _chunks_from_text(FAQ_PATH.read_text(encoding="utf-8"))
    if UPLOADS_DIR.is_dir():
        for doc_path in sorted(UPLOADS_DIR.iterdir()):
            if doc_path.is_file() and doc_path.suffix.lower() in {".md", ".txt"}:
                chunks.extend(_chunks_from_text(doc_path.read_text(encoding="utf-8"), prefix=doc_path.stem))
    return chunks


def list_knowledge_documents() -> list[dict]:
    docs = [
        {
            "filename": FAQ_PATH.name,
            "chunks": len(_chunks_from_text(FAQ_PATH.read_text(encoding="utf-8"))),
            "builtin": True,
        }
    ]
    if UPLOADS_DIR.is_dir():
        for doc_path in sorted(UPLOADS_DIR.iterdir()):
            if doc_path.is_file() and doc_path.suffix.lower() in {".md", ".txt"}:
                docs.append({
                    "filename": doc_path.name,
                    "chunks": len(_chunks_from_text(doc_path.read_text(encoding="utf-8"), prefix=doc_path.stem)),
                    "builtin": False,
                })
    return docs


def save_uploaded_document(filename: str, content: str) -> dict:
    clean_name = Path(filename.strip()).name
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}\.(md|txt)", clean_name):
        raise ValueError("Filename must use letters, numbers, underscores, or hyphens ending in .md or .txt.")
    clean_content = content.strip()
    if not clean_content:
        raise ValueError("Document content cannot be empty.")
    if len(clean_content.encode("utf-8")) > 100 * 1024:
        raise ValueError("Document size must be 100 KB or smaller.")
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    target = (UPLOADS_DIR / clean_name).resolve()
    if target.parent != UPLOADS_DIR.resolve():
        raise ValueError("Invalid upload path.")
    target.write_text(clean_content, encoding="utf-8")
    return {"filename": clean_name, "chunks": len(_chunks_from_text(clean_content, prefix=target.stem)), "builtin": False}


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
