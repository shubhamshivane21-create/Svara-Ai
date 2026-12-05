import secrets

from ..database import Database


def _summary(database: Database, conversation_id: str | None) -> str:
    if not conversation_id:
        return "Customer requested a human handoff before starting a recorded conversation."
    with database.connect() as connection:
        rows = connection.execute(
            "SELECT role, content FROM conversation_events WHERE conversation_id = ? ORDER BY id DESC LIMIT 6",
            (conversation_id,),
        ).fetchall()
    if not rows:
        return "Customer requested a human handoff; no prior conversation turns were recorded."
    return " | ".join(f"{row['role']}: {row['content'][:180]}" for row in reversed(rows))


def request_handoff(database: Database, *, conversation_id: str | None, reason: str,
                    contact_preference: str | None = None, owner_user_id: int | None = None) -> dict:
    reference = f"HND-{secrets.token_hex(3).upper()}"
    summary = _summary(database, conversation_id)
    with database.connect() as connection:
        connection.execute(
            """INSERT INTO handoff_requests
            (handoff_reference, conversation_id, reason, conversation_summary, contact_preference, owner_user_id)
            VALUES (?, ?, ?, ?, ?, ?)""",
            (reference, conversation_id, reason[:500], summary, contact_preference, owner_user_id),
        )
    return {"handoff_reference": reference, "status": "queued", "conversation_summary": summary}


def list_handoffs(database: Database, owner_user_id: int | None) -> list[dict]:
    if owner_user_id is None:
        return []
    with database.connect() as connection:
        rows = connection.execute("SELECT handoff_reference, reason, conversation_summary, status, created_at FROM handoff_requests WHERE owner_user_id = ? ORDER BY id DESC LIMIT 25", (owner_user_id,)).fetchall()
    return [dict(row) for row in rows]
