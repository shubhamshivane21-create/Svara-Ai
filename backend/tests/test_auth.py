import asyncio
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from app import auth
from app.database import Database
from app.dependencies import get_database
from app.main import app


ORIGIN = "http://localhost:5173"


@pytest.fixture
def client(tmp_path: Path):
    database = Database(tmp_path / "auth-test.db")
    database.initialize()
    app.dependency_overrides[get_database] = lambda: database
    with TestClient(app) as test_client:
        yield test_client, database
    app.dependency_overrides.clear()


def csrf(client: TestClient) -> str:
    response = client.get("/auth/session")
    assert response.status_code == 200
    return response.json()["csrf_token"]


def auth_headers(token: str) -> dict[str, str]:
    return {"Origin": ORIGIN, "X-CSRF-Token": token}


def signup(client: TestClient, email: str = "asha@example.com", password: str = "correct horse battery"):
    token = csrf(client)
    return client.post(
        "/auth/register",
        headers=auth_headers(token),
        json={"email": email, "password": password},
    )


def test_email_registration_hashes_password_and_creates_session(client):
    test_client, database = client
    response = signup(test_client, "Asha@Example.com")

    assert response.status_code == 201
    assert response.json()["user"]["email"] == "asha@example.com"
    assert test_client.cookies.get("svara_session")
    assert "httponly" in response.headers["set-cookie"].lower()
    assert "samesite=lax" in response.headers["set-cookie"].lower()
    with database.connect() as connection:
        user = connection.execute("SELECT email, password_hash FROM users").fetchone()
        stored_session = connection.execute("SELECT token_hash FROM auth_sessions").fetchone()
    assert user["password_hash"].startswith("$argon2id$")
    assert user["password_hash"] != "correct horse battery"
    assert stored_session["token_hash"] != test_client.cookies.get("svara_session")
    assert test_client.get("/auth/session").json()["user"]["email"] == "asha@example.com"


def test_email_registration_rejects_duplicate_and_short_password(client):
    test_client, _ = client
    assert signup(test_client).status_code == 201
    duplicate = signup(test_client, "ASHA@example.com")
    short_password = test_client.post(
        "/auth/register",
        headers=auth_headers(csrf(test_client)),
        json={"email": "new@example.com", "password": "short"},
    )

    assert duplicate.status_code == 409
    assert short_password.status_code == 422
    assert short_password.json()["detail"] == "Password must be at least 12 characters."
    assert "short" not in short_password.text


def test_email_login_success_and_invalid_credentials(client):
    test_client, _ = client
    assert signup(test_client).status_code == 201
    test_client.post("/auth/logout", headers=auth_headers(csrf(test_client)))
    token = csrf(test_client)
    success = test_client.post(
        "/auth/login",
        headers=auth_headers(token),
        json={"email": "ASHA@example.com", "password": "correct horse battery"},
    )
    failure = test_client.post(
        "/auth/login",
        headers=auth_headers(success.json()["csrf_token"]),
        json={"email": "asha@example.com", "password": "wrong password"},
    )

    assert success.status_code == 200
    assert success.json()["user"]["email"] == "asha@example.com"
    assert failure.status_code == 401
    assert failure.json()["detail"] == "Email or password is incorrect."


def test_auth_mutations_require_matching_csrf_and_allowed_origin(client):
    test_client, _ = client
    token = csrf(test_client)
    no_token = test_client.post(
        "/auth/register",
        headers={"Origin": ORIGIN},
        json={"email": "asha@example.com", "password": "correct horse battery"},
    )
    wrong_origin = test_client.post(
        "/auth/register",
        headers={"Origin": "https://attacker.example", "X-CSRF-Token": token},
        json={"email": "asha@example.com", "password": "correct horse battery"},
    )

    assert no_token.status_code == 403
    assert wrong_origin.status_code == 403


def test_logout_invalidates_database_session(client):
    test_client, database = client
    assert signup(test_client).status_code == 201
    old_session = test_client.cookies.get("svara_session")
    response = test_client.post("/auth/logout", headers=auth_headers(csrf(test_client)))

    assert response.status_code == 204
    with database.connect() as connection:
        assert connection.execute("SELECT COUNT(*) FROM auth_sessions").fetchone()[0] == 0
    test_client.cookies.set("svara_session", old_session)
    assert test_client.get("/auth/session").json()["user"] is None


def test_additive_schema_migration_is_repeatable_and_preserves_existing_rows(tmp_path):
    database = Database(tmp_path / "legacy.db")
    database.initialize()
    with database.connect() as connection:
        connection.execute("INSERT INTO customers (name, phone) VALUES (?, ?)", ("Existing", "+919811112222"))

    database.initialize()
    with database.connect() as connection:
        existing = connection.execute("SELECT name FROM customers WHERE phone = ?", ("+919811112222",)).fetchone()
        tables = {row["name"] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}

    assert existing["name"] == "Existing"
    assert {"users", "auth_sessions", "google_oauth_states"}.issubset(tables)


def test_google_oauth_state_and_mocked_token_validation_create_user(client, monkeypatch):
    test_client, database = client
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "mock-client-id")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "mock-client-secret")
    start = test_client.get("/auth/google", follow_redirects=False)
    query = parse_qs(urlparse(start.headers["location"]).query)
    state = query["state"][0]

    assert query["redirect_uri"] == ["http://localhost:8000/auth/google/callback"]
    assert query["code_challenge_method"] == ["S256"]
    verifier = test_client.cookies.get(auth.OAUTH_VERIFIER_COOKIE)
    assert query["code_challenge"] == [auth._pkce_challenge(verifier)]
    assert OAUTH_STATE_COOKIE in start.headers["set-cookie"]
    assert test_client.get(
        f"/auth/google/callback?code=mock-code&state=wrong-state",
        follow_redirects=False,
    ).headers["location"].endswith("error=google")

    start = test_client.get("/auth/google", follow_redirects=False)
    state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]

    async def exchange(code, redirect_uri, verifier, settings):
        assert code == "mock-code"
        assert redirect_uri == query["redirect_uri"][0]
        assert verifier == test_client.cookies.get(auth.OAUTH_VERIFIER_COOKIE)
        assert settings.google_client_id == "mock-client-id"
        return "mock-id-token"

    def verify(token, request, audience):
        assert token == "mock-id-token"
        assert audience == "mock-client-id"
        return {
            "sub": "google-user-123",
            "email": "asha@example.com",
            "email_verified": True,
            "aud": "mock-client-id",
            "name": "Asha Patel",
            "iss": "https://accounts.google.com",
            "exp": int(time.time()) + 300,
        }

    monkeypatch.setattr(auth, "exchange_google_code", exchange)
    monkeypatch.setattr(auth.id_token, "verify_oauth2_token", verify)
    callback = test_client.get(
        f"/auth/google/callback?code=mock-code&state={state}",
        follow_redirects=False,
    )

    assert callback.status_code == 303
    assert callback.headers["location"].endswith("success=google")
    assert test_client.get("/auth/session").json()["user"]["email"] == "asha@example.com"
    with database.connect() as connection:
        assert connection.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1


@pytest.mark.parametrize(
    "claims",
    [
        {"email_verified": False, "aud": "mock-client-id"},
        {"email_verified": True, "aud": "different-client"},
    ],
)
def test_google_callback_rejects_unverified_or_wrong_audience_claims(client, monkeypatch, claims):
    test_client, database = client
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "mock-client-id")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "mock-client-secret")
    start = test_client.get("/auth/google", follow_redirects=False)
    state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]

    async def exchange(code, redirect_uri, verifier, settings):
        return "mock-id-token"

    monkeypatch.setattr(auth, "exchange_google_code", exchange)
    monkeypatch.setattr(
        auth.id_token,
        "verify_oauth2_token",
        lambda token, request, audience: {
            "sub": "google-user-123",
            "email": "asha@example.com",
            **claims,
        },
    )
    callback = test_client.get(
        f"/auth/google/callback?code=mock-code&state={state}",
        follow_redirects=False,
    )

    assert callback.status_code == 303
    assert callback.headers["location"].endswith("error=google")
    with database.connect() as connection:
        assert connection.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0


def test_google_code_exchange_uses_mocked_server_response_and_backend_credentials(monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "mock-client-id")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "mock-client-secret")
    settings = auth.get_settings()
    request_data = {}

    class MockResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"id_token": "mock-id-token"}

    class MockClient:
        def __init__(self, timeout):
            assert timeout == 15.0

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, url, *, data):
            request_data.update(url=url, data=data)
            return MockResponse()

    monkeypatch.setattr(auth.httpx, "AsyncClient", MockClient)
    token = asyncio.run(
        auth.exchange_google_code(
            "mock-code", "http://localhost:8000/auth/google/callback", "mock-verifier", settings
        )
    )

    assert token == "mock-id-token"
    assert request_data["url"] == auth.GOOGLE_TOKEN_ENDPOINT
    assert request_data["data"] == {
        "code": "mock-code",
        "client_id": "mock-client-id",
        "client_secret": "mock-client-secret",
        "redirect_uri": "http://localhost:8000/auth/google/callback",
        "grant_type": "authorization_code",
        "code_verifier": "mock-verifier",
    }


def test_session_reuses_existing_anonymous_csrf_cookie(client):
    test_client, _ = client
    first = test_client.get("/auth/session")
    second = test_client.get("/auth/session")

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["csrf_token"] == second.json()["csrf_token"]


def test_google_login_canonicalizes_loopback_host_before_setting_cookies(tmp_path, monkeypatch):
    database = Database(tmp_path / "host-test.db")
    database.initialize()
    app.dependency_overrides[get_database] = lambda: database
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "mock-client-id")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "mock-client-secret")
    try:
        with TestClient(app, base_url="http://127.0.0.1:8000") as loopback_client:
            response = loopback_client.get("/auth/google", follow_redirects=False)
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 307
    assert response.headers["location"] == "http://localhost:8000/auth/google"


def test_google_oauth_concurrent_tabs_both_complete_via_browser_cookie(client, monkeypatch):
    test_client, database = client
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "mock-client-id")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "mock-client-secret")

    tab1_start = test_client.get("/auth/google", follow_redirects=False)
    tab1_query = parse_qs(urlparse(tab1_start.headers["location"]).query)
    tab1_state = tab1_query["state"][0]
    tab1_verifier = test_client.cookies.get(auth.OAUTH_VERIFIER_COOKIE)

    # Second tab starts Google OAuth and overwrites OAUTH_STATE_COOKIE / OAUTH_VERIFIER_COOKIE.
    tab2_start = test_client.get("/auth/google", follow_redirects=False)
    tab2_state = parse_qs(urlparse(tab2_start.headers["location"]).query)["state"][0]
    assert tab2_state != tab1_state

    async def exchange(code, redirect_uri, verifier, settings):
        assert code == "tab1-code"
        assert verifier == tab1_verifier
        return "mock-id-token"

    monkeypatch.setattr(auth, "exchange_google_code", exchange)
    monkeypatch.setattr(
        auth.id_token,
        "verify_oauth2_token",
        lambda token, request, audience, **kwargs: {
            "sub": "google-user-tab1",
            "email": "tab1@example.com",
            "email_verified": True,
            "aud": "mock-client-id",
            "name": "Tab One",
        },
    )

    callback = test_client.get(
        f"/auth/google/callback?code=tab1-code&state={tab1_state}",
        follow_redirects=False,
    )

    assert callback.status_code == 303
    assert callback.headers["location"].endswith("success=google")
    assert test_client.get("/auth/session").json()["user"]["email"] == "tab1@example.com"


OAUTH_STATE_COOKIE = "svara_google_state"


def test_google_link_revokes_unverified_password_and_sessions(client):
    test_client, database = client
    signup(test_client, email="victim@example.com", password="attacker chosen password")
    with database.connect() as connection:
        assert connection.execute("SELECT COUNT(*) FROM auth_sessions").fetchone()[0] == 1

    user = auth._google_user(database, {"sub": "google-victim-1", "email": "victim@example.com", "name": "Victim"})

    assert user["email"] == "victim@example.com"
    with database.connect() as connection:
        row = connection.execute("SELECT password_hash, google_subject FROM users WHERE email = 'victim@example.com'").fetchone()
        assert row["password_hash"] is None and row["google_subject"] == "google-victim-1"
        assert connection.execute("SELECT COUNT(*) FROM auth_sessions").fetchone()[0] == 0
    token = csrf(test_client)
    attempt = test_client.post("/auth/login", headers=auth_headers(token),
                               json={"email": "victim@example.com", "password": "attacker chosen password"})
    assert attempt.status_code == 401
