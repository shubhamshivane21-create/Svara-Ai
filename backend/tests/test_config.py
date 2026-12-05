from pathlib import Path

from app import config


def test_root_env_is_loaded_even_when_started_outside_project_root(tmp_path, monkeypatch):
    root = tmp_path / "project"
    root.mkdir()
    (root / ".env").write_text("SVARA_CONFIG_PATH_TEST=root-loaded\n", encoding="utf-8")
    monkeypatch.setattr(config, "PROJECT_ROOT", root)
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("SVARA_CONFIG_PATH_TEST", raising=False)

    config._load_local_env()

    assert config.os.environ["SVARA_CONFIG_PATH_TEST"] == "root-loaded"


def test_relative_database_path_resolves_from_project_root(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text("", encoding="utf-8")
    monkeypatch.setattr(config, "PROJECT_ROOT", tmp_path)
    monkeypatch.setenv("SVARA_DB_PATH", "data/svara-test.db")
    monkeypatch.chdir(tmp_path.parent)

    settings = config.get_settings()

    assert settings.database_path == Path(tmp_path / "data" / "svara-test.db")


def test_vercel_defaults_sqlite_to_its_writable_tmp_directory(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text("", encoding="utf-8")
    monkeypatch.setattr(config, "PROJECT_ROOT", tmp_path)
    monkeypatch.setenv("VERCEL_ENV", "production")
    monkeypatch.delenv("SVARA_DB_PATH", raising=False)

    settings = config.get_settings()

    assert settings.database_path.as_posix().endswith("/tmp/svara.db")


def test_vercel_api_prefix_routes_to_existing_fastapi_endpoints():
    from fastapi.testclient import TestClient
    from app.main import app

    with TestClient(app) as client:
        response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_vercel_api_prefix_is_included_in_google_oauth_callback(monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app

    monkeypatch.setenv("GOOGLE_CLIENT_ID", "vercel-test-client")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "vercel-test-secret")
    monkeypatch.setenv("SVARA_PUBLIC_BASE_URL", "https://svara.example")
    monkeypatch.setenv("SVARA_FRONTEND_URL", "https://svara.example")
    monkeypatch.setenv("SVARA_FRONTEND_ORIGINS", "https://svara.example")

    with TestClient(app) as client:
        response = client.get("/api/auth/google", follow_redirects=False)

    assert response.status_code == 302
    assert "redirect_uri=https%3A%2F%2Fsvara.example%2Fapi%2Fauth%2Fgoogle%2Fcallback" in response.headers["location"]
