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
