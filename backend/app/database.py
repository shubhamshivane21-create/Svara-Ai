import sqlite3
from contextlib import contextmanager
from pathlib import Path


SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS customers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    phone TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS appointments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    booking_reference TEXT NOT NULL UNIQUE,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    service TEXT NOT NULL,
    appointment_date TEXT NOT NULL,
    appointment_time TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('booked', 'cancelled')),
    idempotency_key TEXT UNIQUE,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    owner_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS appointment_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    appointment_id INTEGER NOT NULL REFERENCES appointments(id),
    event_type TEXT NOT NULL,
    details TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY,
    state TEXT NOT NULL,
    context_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    owner_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS conversation_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT NOT NULL REFERENCES conversations(id),
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'system')),
    content TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS handoff_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    handoff_reference TEXT NOT NULL UNIQUE,
    conversation_id TEXT REFERENCES conversations(id),
    reason TEXT NOT NULL,
    conversation_summary TEXT NOT NULL,
    contact_preference TEXT,
    status TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'closed')),
    owner_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS metrics_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_type TEXT NOT NULL,
    conversation_id TEXT,
    action TEXT,
    outcome TEXT NOT NULL,
    duration_ms REAL NOT NULL,
    error_category TEXT,
    tokens_used INTEGER,
    voice_seconds REAL,
    estimated_cost_inr REAL,
    owner_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    display_name TEXT,
    password_hash TEXT,
    google_subject TEXT UNIQUE,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK (password_hash IS NOT NULL OR google_subject IS NOT NULL)
);

CREATE TABLE IF NOT EXISTS auth_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    token_hash TEXT NOT NULL UNIQUE,
    csrf_token_hash TEXT NOT NULL,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at INTEGER NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS auth_sessions_expiry_idx ON auth_sessions(expires_at);

CREATE TABLE IF NOT EXISTS google_oauth_states (
    state_hash TEXT PRIMARY KEY,
    expires_at INTEGER NOT NULL,
    code_verifier TEXT,
    browser_hash TEXT
);
CREATE INDEX IF NOT EXISTS google_oauth_states_expiry_idx ON google_oauth_states(expires_at);
"""

LEGACY_SLOT_CONSTRAINT = "UNIQUE (appointment_date, appointment_time, status)"
ACTIVE_SLOT_INDEX = (
    "CREATE UNIQUE INDEX IF NOT EXISTS appointments_active_slot_idx "
    "ON appointments(appointment_date, appointment_time) WHERE status = 'booked'"
)
REBUILD_APPOINTMENTS = """
PRAGMA foreign_keys = OFF;
BEGIN;
CREATE TABLE appointments_new (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    booking_reference TEXT NOT NULL UNIQUE,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    service TEXT NOT NULL,
    appointment_date TEXT NOT NULL,
    appointment_time TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('booked', 'cancelled')),
    idempotency_key TEXT UNIQUE,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
INSERT INTO appointments_new SELECT id, booking_reference, customer_id, service, appointment_date,
    appointment_time, status, idempotency_key, created_at, updated_at FROM appointments;
DROP TABLE appointments;
ALTER TABLE appointments_new RENAME TO appointments;
COMMIT;
PRAGMA foreign_keys = ON;
"""


class Database:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _migrate_legacy_slot_constraint(self) -> None:
        """Old databases forbade two cancelled rows in one slot, which made a second cancel crash."""
        raw = sqlite3.connect(self.path, isolation_level=None)
        try:
            row = raw.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'appointments'").fetchone()
            if row and LEGACY_SLOT_CONSTRAINT in row[0]:
                raw.executescript(REBUILD_APPOINTMENTS)
        finally:
            raw.close()

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._migrate_legacy_slot_constraint()
        with self.connect() as connection:
            connection.executescript(SCHEMA)
            connection.execute(ACTIVE_SLOT_INDEX)
            oauth_cols = {
                row["name"]
                for row in connection.execute("PRAGMA table_info(google_oauth_states)")
            }
            if "code_verifier" not in oauth_cols:
                connection.execute("ALTER TABLE google_oauth_states ADD COLUMN code_verifier TEXT")
            if "browser_hash" not in oauth_cols:
                connection.execute("ALTER TABLE google_oauth_states ADD COLUMN browser_hash TEXT")
            self._add_owner_columns(connection)

    @staticmethod
    def _add_owner_columns(connection: sqlite3.Connection) -> None:
        """Add tenant ownership without deleting legacy demo rows."""
        for table in ("appointments", "conversations", "handoff_requests", "metrics_events"):
            columns = {row["name"] for row in connection.execute(f"PRAGMA table_info({table})")}
            if "owner_user_id" not in columns:
                connection.execute(f"ALTER TABLE {table} ADD COLUMN owner_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL")
            connection.execute(
                f"CREATE INDEX IF NOT EXISTS {table}_owner_user_idx ON {table}(owner_user_id)"
            )

