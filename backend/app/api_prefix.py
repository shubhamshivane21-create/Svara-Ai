"""Keep FastAPI's local routes compatible with Vercel's public /api prefix."""
from collections.abc import Awaitable, Callable
from typing import Any


class ApiPrefixMiddleware:
    """Strip only the public Vercel prefix before FastAPI selects a route."""

    def __init__(self, app: Callable[..., Awaitable[Any]]) -> None:
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: Callable[..., Awaitable[Any]], send: Callable[..., Awaitable[Any]]) -> None:
        if scope["type"] in {"http", "websocket"} and scope.get("path", "").startswith("/api/"):
            scope = dict(scope)
            scope["path"] = scope["path"][4:]
            scope["raw_path"] = scope.get("raw_path", b"")[4:]
            scope["root_path"] = f"{scope.get('root_path', '')}/api".rstrip("/")
        await self.app(scope, receive, send)
