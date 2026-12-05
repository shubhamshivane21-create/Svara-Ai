"""Persist only non-sensitive operational measurements for the demo."""
from statistics import mean
from time import perf_counter

from .database import Database


def elapsed_ms(start: float) -> float:
    return round((perf_counter() - start) * 1000, 2)


def record_event(database: Database, *, event_type: str, conversation_id: str | None,
                 action: str | None, outcome: str, duration_ms: float,
                 error_category: str | None = None, tokens_used: int | None = None,
                 voice_seconds: float | None = None, estimated_cost_inr: float | None = None,
                 owner_user_id: int | None = None) -> None:
    with database.connect() as connection:
        connection.execute(
            """INSERT INTO metrics_events
            (event_type, conversation_id, action, outcome, duration_ms, error_category,
             tokens_used, voice_seconds, estimated_cost_inr, owner_user_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (event_type, conversation_id, action, outcome, duration_ms, error_category,
             tokens_used, voice_seconds, estimated_cost_inr, owner_user_id),
        )


def metrics_summary(database: Database, owner_user_id: int | None) -> dict:
    if owner_user_id is None:
        rows = []
    else:
        with database.connect() as connection:
            rows = connection.execute(
                "SELECT duration_ms, outcome FROM metrics_events WHERE event_type = 'conversation_turn' AND owner_user_id = ?",
                (owner_user_id,),
            ).fetchall()
    durations = sorted(row["duration_ms"] for row in rows)
    total = len(durations)
    successful = sum(1 for row in rows if row["outcome"] == "success")
    if durations:
        percentile_index = max(0, min(total - 1, int((total * 0.95) - 0.000001)))
        average = round(mean(durations), 2)
        p95 = durations[percentile_index]
    else:
        average = None
        p95 = None
    return {
        "sample_size": total,
        "success_count": successful,
        "failure_count": total - successful,
        "success_rate": round(successful / total, 4) if total else None,
        "average_turn_latency_ms": average,
        "p95_turn_latency_ms": p95,
        "tokens_used": "not measured: no LLM provider is configured",
        "voice_usage": "not measured: browser speech APIs do not report usage here",
        "estimated_cost": "not measured: no priced provider usage is available",
    }
