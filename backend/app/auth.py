import base64
import hashlib
import hmac
import inspect
import logging
import re
import secrets
import sqlite3
import time
from functools import partial
from typing import Any
from urllib.parse import urlencode, urlsplit

import httpx
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import APIRouter, Depends, HTTPException, Request, Response, WebSocket, status
from fastapi.responses import RedirectResponse
from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2 import id_token
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from .config import Settings, get_settings
from .database import Database
from .dependencies import get_database


router = APIRouter(prefix="/auth", tags=["authentication"])
logger = logging.getLogger(__name__)
password_hasher = PasswordHasher()
SESSION_COOKIE = "svara_session"
CSRF_COOKIE = "svara_csrf"
OAUTH_STATE_COOKIE = "svara_google_state"
OAUTH_VERIFIER_COOKIE = "svara_google_verifier"
OAUTH_BROWSER_COOKIE = "svara_google_browser"
SESSION_MAX_AGE = 60 * 60 * 24 * 7
OAUTH_STATE_MAX_AGE = 10 * 60
EMAIL_PATTERN = re.compile(r"^[^@\s]{1,64}@[^@\s.]+(?:\.[^@\s.]+)+$")
GOOGLE_TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
GOOGLE_AUTH_ENDPOINT = "https://accounts.google.com/o/oauth2/v2/auth"


class EmailPasswordPayload(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class RegistrationPayload(EmailPasswordPayload):
    password: str = Field(min_length=12, max_length=128)


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _pkce_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def _normalize_email(value: str) -> str:
    email = value.strip().casefold()
    if not EMAIL_PATTERN.fullmatch(email):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Enter a valid email address.")
    return email


def _public_base(settings: Settings) -> str:
    parsed = urlsplit(settings.public_base_url)
    local_hosts = {"localhost", "127.0.0.1", "::1"}
    if (
        not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.path not in ("", "/")
        or parsed.query
        or parsed.fragment
    ):
        raise HTTPException(status_code=503, detail="Authentication callback URL is not configured correctly.")
    if parsed.scheme != "https" and not (parsed.scheme == "http" and parsed.hostname in local_hosts):
        raise HTTPException(status_code=503, detail="Authentication callback URL must use HTTPS.")
    return settings.public_base_url.rstrip("/")


def _callback_url(request: Request, settings: Settings) -> str:
    callback_path = request.url_for("google_callback").path
    return f"{_public_base(settings)}{callback_path}"


def _cookie_secure(settings: Settings) -> bool:
    return urlsplit(_public_base(settings)).scheme == "https"


def _frontend_base(settings: Settings) -> str:
    parsed = urlsplit(settings.frontend_url)
    local_hosts = {"localhost", "127.0.0.1", "::1"}
    if (
        not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.path not in ("", "/")
        or parsed.query
        or parsed.fragment
    ):
        raise HTTPException(status_code=503, detail="Frontend authentication URL is not configured correctly.")
    if parsed.scheme != "https" and not (parsed.scheme == "http" and parsed.hostname in local_hosts):
        raise HTTPException(status_code=503, detail="Frontend authentication URL must use HTTPS.")
    if settings.frontend_url not in settings.frontend_origins:
        raise HTTPException(status_code=503, detail="Frontend authentication origin is not allowed.")
    return settings.frontend_url.rstrip("/")


def _csrf_cookie(response: Response, token: str, settings: Settings) -> None:
    response.set_cookie(
        CSRF_COOKIE,
        token,
        max_age=SESSION_MAX_AGE,
        httponly=False,
        secure=_cookie_secure(settings),
        samesite="lax",
        path="/",
    )


def _session_cookie(response: Response, token: str, settings: Settings) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=SESSION_MAX_AGE,
        httponly=True,
        secure=_cookie_secure(settings),
        samesite="lax",
        path="/",
    )


def _clear_auth_cookies(response: Response, settings: Settings) -> None:
    for name in (SESSION_COOKIE, CSRF_COOKIE, OAUTH_STATE_COOKIE, OAUTH_VERIFIER_COOKIE):
        response.delete_cookie(
            name,
            path="/",
            secure=_cookie_secure(settings),
            httponly=name != CSRF_COOKIE,
            samesite="lax",
        )


def _current_session(request: Request, database: Database) -> sqlite3.Row | None:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    now = int(time.time())
    with database.connect() as connection:
        connection.execute("DELETE FROM auth_sessions WHERE expires_at <= ?", (now,))
        return connection.execute(
            """SELECT s.token_hash, s.csrf_token_hash, s.user_id, u.id, u.email, u.display_name
               FROM auth_sessions s JOIN users u ON u.id = s.user_id
               WHERE s.token_hash = ? AND s.expires_at > ?""",
            (_digest(token), now),
        ).fetchone()


def _validate_csrf(request: Request, session: sqlite3.Row | None, settings: Settings) -> str:
    origin = request.headers.get("origin", "").rstrip("/")
    if origin not in settings.frontend_origins:
        raise HTTPException(status_code=403, detail="Request origin was not accepted.")
    cookie_token = request.cookies.get(CSRF_COOKIE, "")
    header_token = request.headers.get("x-csrf-token", "")
    if not cookie_token or not header_token or not hmac.compare_digest(cookie_token, header_token):
        raise HTTPException(status_code=403, detail="CSRF validation failed.")
    if session and not hmac.compare_digest(_digest(cookie_token), session["csrf_token_hash"]):
        raise HTTPException(status_code=403, detail="CSRF validation failed.")
    return cookie_token


def _create_session(database: Database, user_id: int, previous_token: str | None = None) -> tuple[str, str]:
    session_token = secrets.token_urlsafe(32)
    csrf_token = secrets.token_urlsafe(32)
    with database.connect() as connection:
        now = int(time.time())
        connection.execute("DELETE FROM auth_sessions WHERE expires_at <= ?", (now,))
        if previous_token:
            connection.execute("DELETE FROM auth_sessions WHERE token_hash = ?", (_digest(previous_token),))
        connection.execute(
            "INSERT INTO auth_sessions (token_hash, csrf_token_hash, user_id, expires_at) VALUES (?, ?, ?, ?)",
            (_digest(session_token), _digest(csrf_token), user_id, now + SESSION_MAX_AGE),
        )
    return session_token, csrf_token


def _user_payload(row: sqlite3.Row) -> dict[str, Any]:
    return {"id": row["id"], "email": row["email"], "name": row["display_name"]}


def optional_current_user(request: Request, database: Database = Depends(get_database)) -> dict[str, Any] | None:
    """Return the authenticated account when present; never treat a guest as an account."""
    session = _current_session(request, database)
    return _user_payload(session) if session is not None else None


def websocket_current_user_id(websocket: WebSocket, database: Database) -> int | None:
    """Read the same HttpOnly session cookie for a WebSocket upgrade."""
    from http.cookies import SimpleCookie

    cookies = SimpleCookie()
    cookies.load(websocket.headers.get("cookie", ""))
    token = cookies.get(SESSION_COOKIE)
    if not token:
        return None
    now = int(time.time())
    with database.connect() as connection:
        row = connection.execute(
            "SELECT user_id FROM auth_sessions WHERE token_hash = ? AND expires_at > ?",
            (_digest(token.value), now),
        ).fetchone()
    return int(row["user_id"]) if row else None


@router.get("/session")
def auth_session(
    request: Request,
    response: Response,
    database: Database = Depends(get_database),
) -> dict[str, Any]:
    session = _current_session(request, database)
    csrf_token = request.cookies.get(CSRF_COOKIE, "")
    if session is None:
        if len(csrf_token) < 32:
            csrf_token = secrets.token_urlsafe(32)
    elif not hmac.compare_digest(_digest(csrf_token), session["csrf_token_hash"]):
        csrf_token = secrets.token_urlsafe(32)
        with database.connect() as connection:
            connection.execute(
                "UPDATE auth_sessions SET csrf_token_hash = ? WHERE token_hash = ?",
                (_digest(csrf_token), session["token_hash"]),
            )
    _csrf_cookie(response, csrf_token, get_settings())
    response.headers["Cache-Control"] = "no-store"
    return {"user": _user_payload(session) if session else None, "csrf_token": csrf_token}


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(
    payload: RegistrationPayload,
    request: Request,
    response: Response,
    database: Database = Depends(get_database),
) -> dict[str, Any]:
    settings = get_settings()
    _validate_csrf(request, None, settings)
    email = _normalize_email(payload.email)
    password_hash = password_hasher.hash(payload.password)
    try:
        with database.connect() as connection:
            cursor = connection.execute(
                "INSERT INTO users (email, password_hash) VALUES (?, ?)",
                (email, password_hash),
            )
            user_id = cursor.lastrowid
    except sqlite3.IntegrityError as error:
        raise HTTPException(status_code=409, detail="An account with that email already exists.") from error
    session_token, csrf_token = _create_session(database, user_id, request.cookies.get(SESSION_COOKIE))
    _session_cookie(response, session_token, settings)
    _csrf_cookie(response, csrf_token, settings)
    response.headers["Cache-Control"] = "no-store"
    return {"user": {"id": user_id, "email": email, "name": None}, "csrf_token": csrf_token}


@router.post("/login")
def login(
    payload: EmailPasswordPayload,
    request: Request,
    response: Response,
    database: Database = Depends(get_database),
) -> dict[str, Any]:
    settings = get_settings()
    _validate_csrf(request, None, settings)
    email = _normalize_email(payload.email)
    with database.connect() as connection:
        user = connection.execute(
            "SELECT id, email, display_name, password_hash FROM users WHERE email = ?",
            (email,),
        ).fetchone()
    verified = False
    if user and user["password_hash"]:
        try:
            verified = password_hasher.verify(user["password_hash"], payload.password)
        except (VerifyMismatchError, InvalidHashError):
            verified = False
    if not verified:
        raise HTTPException(status_code=401, detail="Email or password is incorrect.")
    session_token, csrf_token = _create_session(database, user["id"], request.cookies.get(SESSION_COOKIE))
    _session_cookie(response, session_token, settings)
    _csrf_cookie(response, csrf_token, settings)
    response.headers["Cache-Control"] = "no-store"
    return {"user": _user_payload(user), "csrf_token": csrf_token}


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    response: Response,
    database: Database = Depends(get_database),
) -> Response:
    settings = get_settings()
    session = _current_session(request, database)
    _validate_csrf(request, session, settings)
    if session is not None:
        with database.connect() as connection:
            connection.execute("DELETE FROM auth_sessions WHERE token_hash = ?", (session["token_hash"],))
    _clear_auth_cookies(response, settings)
    response.status_code = status.HTTP_204_NO_CONTENT
    response.headers["Cache-Control"] = "no-store"
    return response


async def exchange_google_code(code: str, redirect_uri: str, verifier: str, settings: Settings) -> str:
    if not settings.google_client_id or not settings.google_client_secret:
        raise HTTPException(status_code=503, detail="Google sign-in is not configured.")
    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.post(
            GOOGLE_TOKEN_ENDPOINT,
            data={
                "code": code,
                "client_id": settings.google_client_id,
                "client_secret": settings.google_client_secret,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
                "code_verifier": verifier,
            },
        )
        response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("Google token response was invalid.")
    token = payload.get("id_token")
    if not isinstance(token, str) or not token:
        raise ValueError("Google token response did not contain an ID token.")
    return token


def verify_google_token(token: str, client_id: str) -> dict[str, Any]:
    google_request = partial(GoogleRequest(), timeout=10)
    verify_kwargs: dict[str, Any] = {}
    if "clock_skew_in_seconds" in inspect.signature(id_token.verify_oauth2_token).parameters:
        verify_kwargs["clock_skew_in_seconds"] = 60
    claims = id_token.verify_oauth2_token(token, google_request, audience=client_id, **verify_kwargs)
    if not isinstance(claims, dict):
        raise ValueError("Google token claims are invalid.")
    if claims.get("email_verified") is not True:
        raise ValueError("Google email address is not verified.")
    audience = claims.get("aud")
    if audience != client_id and not (isinstance(audience, list) and client_id in audience):
        raise ValueError("Google token audience does not match this application.")
    if claims.get("azp") not in (None, client_id):
        raise ValueError("Google token authorized party does not match this application.")
    subject = claims.get("sub")
    email = claims.get("email")
    if not isinstance(subject, str) or not subject or not isinstance(email, str):
        raise ValueError("Google identity claims are incomplete.")
    claims["email"] = _normalize_email(email)
    return claims


def _google_user(database: Database, claims: dict[str, Any]) -> sqlite3.Row:
    name = claims.get("name")
    display_name = name.strip()[:200] if isinstance(name, str) and name.strip() else None
    try:
        with database.connect() as connection:
            user = connection.execute(
                "SELECT id, email, display_name FROM users WHERE google_subject = ?",
                (claims["sub"],),
            ).fetchone()
            if user:
                return user
            existing = connection.execute(
                "SELECT id, email, display_name, google_subject FROM users WHERE email = ?",
                (claims["email"],),
            ).fetchone()
            if existing:
                if existing["google_subject"] is not None:
                    raise HTTPException(status_code=409, detail="This Google account is already linked elsewhere.")
                # Password registration does not verify email ownership, so someone could have
                # pre-registered this address. Linking proves the real owner via Google, therefore the
                # unverified password and any sessions created with it are revoked (pre-hijacking defence).
                connection.execute(
                    "UPDATE users SET google_subject = ?, password_hash = NULL, display_name = COALESCE(display_name, ?), updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                    (claims["sub"], display_name, existing["id"]),
                )
                connection.execute("DELETE FROM auth_sessions WHERE user_id = ?", (existing["id"],))
                return connection.execute(
                    "SELECT id, email, display_name FROM users WHERE id = ?",
                    (existing["id"],),
                ).fetchone()
            cursor = connection.execute(
                "INSERT INTO users (email, display_name, google_subject) VALUES (?, ?, ?)",
                (claims["email"], display_name, claims["sub"]),
            )
            return connection.execute(
                "SELECT id, email, display_name FROM users WHERE id = ?",
                (cursor.lastrowid,),
            ).fetchone()
    except sqlite3.IntegrityError as error:
        raise HTTPException(status_code=409, detail="This Google account could not be linked.") from error


def _frontend_redirect(settings: Settings, *, error: str | None = None) -> RedirectResponse:
    target = f"{_frontend_base(settings)}/signin"
    if error:
        target += "?" + urlencode({"error": error})
    else:
        target += "?success=google"
    return RedirectResponse(target, status_code=status.HTTP_303_SEE_OTHER, headers={"Cache-Control": "no-store"})


@router.get("/google")
def google_login(
    request: Request,
    database: Database = Depends(get_database),
) -> Response:
    settings = get_settings()
    if not settings.google_client_id or not settings.google_client_secret:
        return _frontend_redirect(settings, error="google")
    public_base = _public_base(settings)
    expected_host = urlsplit(public_base).hostname
    local_hosts = {"localhost", "127.0.0.1", "::1"}
    if (
        request.url.hostname in local_hosts
        and expected_host in local_hosts
        and request.url.hostname != expected_host
    ):
        return RedirectResponse(
            f"{public_base}{request.url.path}",
            status_code=status.HTTP_307_TEMPORARY_REDIRECT,
            headers={"Cache-Control": "no-store"},
        )
    callback_url = _callback_url(request, settings)
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    browser_token = request.cookies.get(OAUTH_BROWSER_COOKIE) or secrets.token_urlsafe(32)
    expires_at = int(time.time()) + OAUTH_STATE_MAX_AGE
    with database.connect() as connection:
        connection.execute("DELETE FROM google_oauth_states WHERE expires_at <= ?", (int(time.time()),))
        connection.execute(
            "INSERT INTO google_oauth_states (state_hash, expires_at, code_verifier, browser_hash) VALUES (?, ?, ?, ?)",
            (_digest(state), expires_at, verifier, _digest(browser_token)),
        )
    query = urlencode({
        "client_id": settings.google_client_id,
        "redirect_uri": callback_url,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "prompt": "select_account",
        "code_challenge": _pkce_challenge(verifier),
        "code_challenge_method": "S256",
    })
    redirect = RedirectResponse(f"{GOOGLE_AUTH_ENDPOINT}?{query}", status_code=302)
    redirect.set_cookie(
        OAUTH_STATE_COOKIE,
        state,
        max_age=OAUTH_STATE_MAX_AGE,
        httponly=True,
        secure=_cookie_secure(settings),
        samesite="lax",
        path="/",
    )
    redirect.set_cookie(
        OAUTH_VERIFIER_COOKIE,
        verifier,
        max_age=OAUTH_STATE_MAX_AGE,
        httponly=True,
        secure=_cookie_secure(settings),
        samesite="lax",
        path="/",
    )
    redirect.set_cookie(
        OAUTH_BROWSER_COOKIE,
        browser_token,
        max_age=SESSION_MAX_AGE,
        httponly=True,
        secure=_cookie_secure(settings),
        samesite="lax",
        path="/",
    )
    redirect.headers["Cache-Control"] = "no-store"
    return redirect


@router.get("/google/callback", name="google_callback")
async def google_callback(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    database: Database = Depends(get_database),
) -> Response:
    settings = get_settings()
    state_cookie = request.cookies.get(OAUTH_STATE_COOKIE, "")
    verifier_cookie = request.cookies.get(OAUTH_VERIFIER_COOKIE, "")
    browser_cookie = request.cookies.get(OAUTH_BROWSER_COOKIE, "")
    if not state:
        logger.warning("Google OAuth callback missing state query parameter.")
        redirect = _frontend_redirect(settings, error="google")
        _clear_oauth_cookie(redirect, settings)
        return redirect

    with database.connect() as connection:
        row = connection.execute(
            "SELECT code_verifier, browser_hash FROM google_oauth_states WHERE state_hash = ? AND expires_at > ?",
            (_digest(state), int(time.time())),
        ).fetchone()
        state_valid = False
        if row is not None:
            cursor = connection.execute(
                "DELETE FROM google_oauth_states WHERE state_hash = ?",
                (_digest(state),),
            )
            state_valid = cursor.rowcount == 1

    matches_state_cookie = bool(
        state_cookie and verifier_cookie and hmac.compare_digest(state, state_cookie)
    )
    matches_browser_cookie = bool(
        browser_cookie
        and row is not None
        and row["browser_hash"]
        and row["code_verifier"]
        and hmac.compare_digest(_digest(browser_cookie), row["browser_hash"])
    )
    if not state_valid or (not matches_state_cookie and not matches_browser_cookie):
        logger.warning(
            "Google OAuth callback state mismatch (state_valid=%s, state_cookie=%s, browser_cookie=%s).",
            state_valid,
            bool(state_cookie),
            bool(browser_cookie),
        )
        redirect = _frontend_redirect(settings, error="google")
        _clear_oauth_cookie(redirect, settings)
        return redirect

    if error or not code:
        logger.warning("Google OAuth callback returned provider error=%s.", error or "missing_code")
        redirect = _frontend_redirect(settings, error="cancelled" if error == "access_denied" else "google")
        _clear_oauth_cookie(redirect, settings)
        return redirect

    verifier = verifier_cookie if matches_state_cookie else str(row["code_verifier"])

    try:
        token = await exchange_google_code(code, _callback_url(request, settings), verifier, settings)
        claims = await run_in_threadpool(verify_google_token, token, settings.google_client_id or "")
        user = _google_user(database, claims)
    except httpx.HTTPStatusError as exc:
        oauth_error = ""
        try:
            payload = exc.response.json()
            if isinstance(payload, dict) and isinstance(payload.get("error"), str):
                oauth_error = payload["error"]
        except ValueError:
            oauth_error = ""
        logger.warning(
            "Google OAuth token exchange failed (status=%s, error=%s).",
            exc.response.status_code,
            oauth_error or "unknown",
        )
        redirect = _frontend_redirect(settings, error="google")
        _clear_oauth_cookie(redirect, settings)
        return redirect
    except (httpx.HTTPError, GoogleAuthError, ValueError, KeyError, HTTPException) as exc:
        logger.warning("Google OAuth callback failed (%s): %s", type(exc).__name__, exc)
        redirect = _frontend_redirect(settings, error="google")
        _clear_oauth_cookie(redirect, settings)
        return redirect

    session_token, csrf_token = _create_session(database, user["id"], request.cookies.get(SESSION_COOKIE))
    redirect = _frontend_redirect(settings)
    _session_cookie(redirect, session_token, settings)
    _csrf_cookie(redirect, csrf_token, settings)
    _clear_oauth_cookie(redirect, settings)
    return redirect


def _clear_oauth_cookie(response: Response, settings: Settings) -> None:
    for name in (OAUTH_STATE_COOKIE, OAUTH_VERIFIER_COOKIE):
        response.delete_cookie(
            name,
            path="/",
            secure=_cookie_secure(settings),
            httponly=True,
            samesite="lax",
        )
