from __future__ import annotations

from dataclasses import dataclass

import jwt
from fastmcp.exceptions import ToolError
from fastmcp.server.dependencies import get_http_headers

from mcp_server.config import settings


@dataclass(frozen=True)
class StoreContext:
    store_id: int
    store_name: str
    manager_name: str
    role: str = "store_manager"


def require_store_context() -> StoreContext:
    """Validate Bearer JWT from current HTTP request and return tenant context."""
    headers = get_http_headers(include={"authorization"})
    auth_header = headers.get("authorization", "")

    if not auth_header.lower().startswith("bearer "):
        raise ToolError("Authentication required: missing Bearer token.")

    token = auth_header.split(" ", 1)[1].strip()
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
        )
    except jwt.ExpiredSignatureError as exc:
        raise ToolError("Session expired. Please log in again.") from exc
    except jwt.InvalidTokenError as exc:
        raise ToolError("Invalid authentication token.") from exc

    store_id = payload.get("store_id")
    if not isinstance(store_id, int) or store_id <= 0:
        raise ToolError("Token missing valid store_id claim.")

    return StoreContext(
        store_id=store_id,
        store_name=str(payload.get("store_name", f"Store #{store_id}")),
        manager_name=str(payload.get("manager_name", "Unknown")),
        role=str(payload.get("role", "store_manager")),
    )