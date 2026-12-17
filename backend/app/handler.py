"""API Gateway HTTP API v2 Lambda handler."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Any

from app.auth import AuthError, extract_actor, require_role


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _response(status_code: int, body: dict[str, Any]) -> dict[str, Any]:
    return {
        "statusCode": status_code,
        "headers": {
            "Content-Type": "application/json",
            "Cache-Control": "no-store",
        },
        "body": json.dumps(body, separators=(",", ":")),
    }


def _error_response(status_code: int, code: str, message: str, request_id: str) -> dict[str, Any]:
    return _response(
        status_code,
        {
            "error": {
                "code": code,
                "message": message,
                "requestId": request_id,
            }
        },
    )


def _get_request_id(event: dict[str, Any], context: Any) -> str:
    rc = event.get("requestContext") or {}
    if rc.get("requestId"):
        return str(rc["requestId"])
    if context is not None and getattr(context, "aws_request_id", None):
        return str(context.aws_request_id)
    return "local"


def _get_method_and_path(event: dict[str, Any]) -> tuple[str, str]:
    rc = event.get("requestContext") or {}
    http_info = rc.get("http") or {}
    method = str(http_info.get("method") or event.get("httpMethod") or "GET").upper()
    path = str(http_info.get("path") or event.get("rawPath") or "/")
    return method, path


def handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    """Main HTTP API entrypoint."""
    request_id = _get_request_id(event, context)
    method, path = _get_method_and_path(event)

    try:
        if method == "GET" and path == "/health":
            return _response(
                200,
                {
                    "data": {
                        "status": "ok",
                        "service": "winterbridge-api",
                        "time": _utc_now_iso(),
                    }
                },
            )

        actor = extract_actor(event)

        if method == "GET" and path == "/overview":
            require_role(actor, ("coordinator", "volunteer"))
            workspace_id = os.environ.get("WORKSPACE_ID", "demo")
            return _response(
                200,
                {
                    "data": {
                        "workspaceId": workspace_id,
                        "actor": {"sub": actor.sub, "role": actor.role},
                        "totals": {
                            "available": 0,
                            "committed": 0,
                            "delivered": 0,
                            "unassignedNeed": 0,
                        },
                        "ledger": [],
                        "planStatus": "EMPTY",
                        "urgentRequests": [],
                    }
                },
            )

        return _error_response(404, "NOT_FOUND", f"Route not found: {method} {path}", request_id)
    except AuthError as exc:
        return _error_response(exc.status_code, exc.code, exc.message, request_id)
    except Exception:
        return _error_response(500, "INTERNAL_ERROR", "An unexpected error occurred.", request_id)
