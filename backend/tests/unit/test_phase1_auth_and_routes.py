"""Unit tests for Phase 1 foundation: /health, auth claims, and protected /overview."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import boto3
from botocore.stub import Stubber

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.handler import handler
from app.stream_handler import handler as stream_handler


def _http_event(method: str, path: str, claims: dict | None = None) -> dict:
    event = {
        "version": "2.0",
        "routeKey": f"{method} {path}",
        "rawPath": path,
        "requestContext": {
            "requestId": "req-test-123",
            "http": {"method": method, "path": path},
        },
    }
    if claims is not None:
        event["requestContext"]["authorizer"] = {"jwt": {"claims": claims}}
    return event


def test_health_is_public() -> None:
    res = handler(_http_event("GET", "/health"))
    assert res["statusCode"] == 200
    body = json.loads(res["body"])
    assert body["data"]["status"] == "ok"
    assert body["data"]["service"] == "winterbridge-api"
    assert body["data"]["time"].endswith("Z")


def test_overview_requires_auth_claims() -> None:
    res = handler(_http_event("GET", "/overview"))
    assert res["statusCode"] == 401
    body = json.loads(res["body"])
    assert body["error"]["code"] == "UNAUTHORIZED"
    assert body["error"]["requestId"] == "req-test-123"


def test_overview_rejects_missing_group() -> None:
    res = handler(
        _http_event("GET", "/overview", {"sub": "user-1", "cognito:groups": []})
    )
    assert res["statusCode"] == 403
    body = json.loads(res["body"])
    assert body["error"]["code"] == "FORBIDDEN"


def test_overview_accepts_coordinator_and_volunteer_group_formats(monkeypatch) -> None:
    monkeypatch.setenv("TABLE_NAME", "WinterBridgeTable")
    monkeypatch.setenv("WORKSPACE_ID", "demo")
    for groups in (["coordinator"], "[coordinator]", "volunteer", "[volunteer]"):
        ddb = boto3.client("dynamodb", region_name="ap-south-1")
        stubber = Stubber(ddb)
        for _ in range(4):
            stubber.add_response("query", {"Items": []})
        stubber.add_response("get_item", {})
        stubber.add_response("query", {"Count": 0})
        with stubber:
            res = handler(
                _http_event("GET", "/overview", {"sub": "user-1", "cognito:groups": groups}),
                ddb=ddb,
            )
        assert res["statusCode"] == 200
        body = json.loads(res["body"])
        assert body["data"]["workspaceId"] == "demo"
        assert body["data"]["actor"]["sub"] == "user-1"
        assert body["data"]["actor"]["role"] in ("coordinator", "volunteer")


def test_unknown_route_returns_404() -> None:
    res = handler(
        _http_event("GET", "/does-not-exist", {"sub": "user-1", "cognito:groups": ["coordinator"]})
    )
    assert res["statusCode"] == 404
    body = json.loads(res["body"])
    assert body["error"]["code"] == "NOT_FOUND"


def test_stream_handler_skeleton() -> None:
    res = stream_handler({"Records": []})
    assert res == {"batchItemFailures": []}
