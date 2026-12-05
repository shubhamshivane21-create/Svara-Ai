from dataclasses import dataclass, field
from pathlib import Path
import os

from .agent.speech import ELEVENLABS_SHARED_VOICE_ID


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _load_local_env() -> None:
    """Load simple KEY=value entries from the project .env without logging values."""
    env_file = PROJECT_ROOT / ".env"
    if not env_file.is_file():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _bounded_int_env(name: str, default: int, minimum: int, maximum: int) -> int:
    """Read a non-secret duration setting without allowing invalid provider values."""
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError:
        return default
    return value if minimum <= value <= maximum else default


@dataclass(frozen=True)
class Settings:
    database_path: Path
    timezone: str = "Asia/Kolkata"
    gemini_api_key: str | None = field(default=None, repr=False)
    deepgram_api_key: str | None = field(default=None, repr=False)
    elevenlabs_api_key: str | None = field(default=None, repr=False)
    elevenlabs_voice_id: str | None = None
    speech_language: str = "en-IN"
    deepgram_endpointing_ms: int = 750
    deepgram_utterance_end_ms: int = 1300
    google_client_id: str | None = field(default=None, repr=False)
    google_client_secret: str | None = field(default=None, repr=False)
    public_base_url: str = "http://localhost:8000"
    frontend_url: str = "http://localhost:5173"
    frontend_origins: tuple[str, ...] = ("http://localhost:5173", "http://127.0.0.1:5173")


def get_settings() -> Settings:
    _load_local_env()
    # Vercel functions can write only to /tmp. A managed database must be used
    # for durable production records, but this keeps the hackathon demo healthy
    # when no external database has been configured yet.
    is_vercel = any(
        os.getenv(name)
        for name in ("VERCEL", "VERCEL_ENV", "VERCEL_URL", "VERCEL_REGION")
    )
    default_database_path = "/tmp/svara.db" if is_vercel else "svara.db"
    database_path = Path(os.getenv("SVARA_DB_PATH") or default_database_path)
    if not database_path.is_absolute():
        database_path = PROJECT_ROOT / database_path
    frontend_origins = tuple(
        origin.strip().rstrip("/")
        for origin in os.getenv(
            "SVARA_FRONTEND_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
        ).split(",")
        if origin.strip()
    )
    return Settings(database_path=database_path, timezone=os.getenv("SVARA_TIMEZONE", "Asia/Kolkata"),
                    gemini_api_key=os.getenv("GEMINI_API_KEY") or None,
                    deepgram_api_key=os.getenv("DEEPGRAM_API_KEY") or None,
                    elevenlabs_api_key=os.getenv("ELEVENLABS_API_KEY") or None,
                    elevenlabs_voice_id=(
                        os.getenv("SVARA_ELEVENLABS_VOICE_ID")
                        or os.getenv("ELEVENLABS_VOICE_ID")
                        or ELEVENLABS_SHARED_VOICE_ID
                    ),
                    speech_language=os.getenv("SVARA_SPEECH_LANGUAGE", "en-IN"),
                    deepgram_endpointing_ms=_bounded_int_env("SVARA_DEEPGRAM_ENDPOINTING_MS", 750, 100, 3000),
                    deepgram_utterance_end_ms=_bounded_int_env("SVARA_DEEPGRAM_UTTERANCE_END_MS", 1300, 1000, 5000),
                    google_client_id=os.getenv("GOOGLE_CLIENT_ID") or None,
                    google_client_secret=os.getenv("GOOGLE_CLIENT_SECRET") or None,
                    public_base_url=os.getenv("SVARA_PUBLIC_BASE_URL", "http://localhost:8000").rstrip("/"),
                    frontend_url=os.getenv("SVARA_FRONTEND_URL", "http://localhost:5173").rstrip("/"),
                    frontend_origins=frontend_origins)


def provider_status() -> dict:
    settings = get_settings()
    elevenlabs_ready = bool(settings.elevenlabs_api_key and settings.elevenlabs_voice_id)
    return {
        "conversation": {"provider": "local_rule_based", "configured": True, "mode": "active fallback"},
        "llm": {"provider": "gemini", "configured": bool(settings.gemini_api_key), "mode": "live intent classification" if settings.gemini_api_key else "adapter unavailable"},
        "speech_to_text": {
            "provider": "deepgram",
            "configured": bool(settings.deepgram_api_key),
            "mode": (
                f"Nova-3 streaming transcription active ({settings.speech_language}; "
                f"endpointing {settings.deepgram_endpointing_ms} ms)"
                if settings.deepgram_api_key else "text fallback active"
            ),
        },
        "text_to_speech": {
            "provider": "elevenlabs" if elevenlabs_ready else "browser speechSynthesis",
            "configured": elevenlabs_ready,
            "mode": (
                "server-generated ElevenLabs speech active"
                if elevenlabs_ready else "browser speech playback active; configure both ElevenLabs values to use the selected voice"
            ),
        },
    }

