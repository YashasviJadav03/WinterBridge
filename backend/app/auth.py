"""Cognito JWT claim extraction and role/ownership helpers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


class AuthError(Exception):
    """Raised when authentication or authorization fails."""

    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


@dataclass(frozen=True)
class Actor:
    sub: str
    role: str  # "coordinator" | "volunteer"
    groups: tuple[str, ...]


def _parse_groups(raw_groups: Any) -> tuple[str, ...]:
    if raw_groups is None:
        return ()
    if isinstance(raw_groups, (list, tuple)):
        return tuple(str(g).strip() for g in raw_groups if str(g).strip())
    if isinstance(raw_groups, str):
        cleaned = raw_groups.strip()
        if cleaned.startswith("[") and cleaned.endswith("]"):
            cleaned = cleaned[1:-1]
        if not cleaned:
            return ()
        parts = [p.strip().strip('"').strip("'") for p in cleaned.replace(",", " ").split()]
        return tuple(p for p in parts if p)
    return ()


def extract_actor(event: dict[str, Any]) -> Actor:
    """Extract and validate the authenticated Cognito actor from HTTP API v2 event."""
    request_context = event.get("requestContext") or {}
    authorizer = request_context.get("authorizer") or {}
    jwt_data = authorizer.get("jwt") or {}
    claims = jwt_data.get("claims") or {}

    sub = claims.get("sub")
    if not sub or not isinstance(sub, str):
        raise AuthError(401, "UNAUTHORIZED", "Missing authenticated subject.")

    groups = _parse_groups(claims.get("cognito:groups"))
    if "coordinator" in groups:
        role = "coordinator"
    elif "volunteer" in groups:
        role = "volunteer"
    elif "viewer" in groups:
        role = "viewer"
    else:
        raise AuthError(403, "FORBIDDEN", "User does not belong to an authorized role.")

    return Actor(sub=sub, role=role, groups=groups)


def require_role(actor: Actor, allowed_roles: tuple[str, ...]) -> None:
    """Ensure the actor holds one of the allowed roles."""
    if actor.role not in allowed_roles:
        raise AuthError(403, "FORBIDDEN", "Insufficient role permissions.")
