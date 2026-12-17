"""Unit tests for Phase 3: stream-triggered planner, bracketed counts, freshness, and refresh."""

from __future__ import annotations

import json
import sys
from decimal import Decimal
from pathlib import Path

import boto3
from botocore.stub import Stubber

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.handler import handler
from app.store import serialize_item
from app.stream_handler import handler as stream_handler


def _add_snapshot_responses(stubber: Stubber, c1: int, c2: int) -> None:
    stubber.add_response("query", {"Count": c1})
    stubber.add_response(
        "query",
        {"Items": [serialize_item({"PK": "WS#demo", "SK": "CENTER#c01", "id": "c01", "name": "C1", "lat": Decimal("23.22"), "lon": Decimal("72.65"), "active": True})]},
    )
    stubber.add_response(
        "query",
        {"Items": [serialize_item({"PK": "WS#demo", "SK": "STOCK#c01#BLANKET", "centerId": "c01", "item": "BLANKET", "available": 100})]},
    )
    stubber.add_response(
        "query",
        {"Items": [serialize_item({"PK": "WS#demo", "SK": "SHELTER#s01", "id": "s01", "name": "S1", "lat": Decimal("23.20"), "lon": Decimal("72.67"), "active": True})]},
    )
    stubber.add_response(
        "query",
        {"Items": [serialize_item({"PK": "WS#demo", "SK": "REQ#s01#BLANKET", "shelterId": "s01", "item": "BLANKET", "outstanding": 80, "priority": 3, "createdAt": "2026-12-17T06:00:00Z"})]},
    )
    stubber.add_response("query", {"Count": c2})


def _stream_event(sk: str = "EVENT#01", event_name: str = "INSERT", seq: str = "1001") -> dict:
    return {
        "Records": [
            {
                "eventName": event_name,
                "dynamodb": {
                    "SequenceNumber": seq,
                    "Keys": {"PK": {"S": "WS#demo"}, "SK": {"S": sk}},
                    "NewImage": {"createdAt": {"S": "2026-12-17T06:00:00Z"}},
                },
            }
        ]
    }


def test_stream_ignores_non_event_or_modify(monkeypatch) -> None:
    monkeypatch.setenv("TABLE_NAME", "WinterBridgeTable")
    ddb = boto3.client("dynamodb", region_name="ap-south-1")
    assert stream_handler(_stream_event(sk="PLAN#CURRENT", event_name="INSERT"), ddb=ddb) == {"batchItemFailures": []}
    assert stream_handler(_stream_event(sk="EVENT#01", event_name="MODIFY"), ddb=ddb) == {"batchItemFailures": []}


def test_stream_recomputes_and_handles_stale_conditional_put(monkeypatch) -> None:
    monkeypatch.setenv("TABLE_NAME", "WinterBridgeTable")
    monkeypatch.setenv("WORKSPACE_ID", "demo")
    ddb = boto3.client("dynamodb", region_name="ap-south-1")
    stubber = Stubber(ddb)
    _add_snapshot_responses(stubber, c1=5, c2=5)
    stubber.add_client_error("put_item", service_error_code="ConditionalCheckFailedException")

    with stubber:
        res = stream_handler(_stream_event(), ddb=ddb)
    assert res == {"batchItemFailures": []}


def test_stream_returns_partial_batch_failure_when_count_drifts(monkeypatch) -> None:
    monkeypatch.setenv("TABLE_NAME", "WinterBridgeTable")
    monkeypatch.setenv("WORKSPACE_ID", "demo")
    ddb = boto3.client("dynamodb", region_name="ap-south-1")
    stubber = Stubber(ddb)
    for _ in range(3):
        _add_snapshot_responses(stubber, c1=5, c2=6)

    with stubber:
        res = stream_handler(_stream_event(seq="seq-42"), ddb=ddb)
    assert res == {"batchItemFailures": [{"itemIdentifier": "seq-42"}]}


def test_get_plan_freshness_states_and_refresh(monkeypatch) -> None:
    monkeypatch.setenv("TABLE_NAME", "WinterBridgeTable")
    monkeypatch.setenv("WORKSPACE_ID", "demo")
    ddb = boto3.client("dynamodb", region_name="ap-south-1")
    stubber = Stubber(ddb)

    # 1. EMPTY
    stubber.add_response("get_item", {})
    stubber.add_response("query", {"Count": 0})
    # 2. UPDATING
    stubber.add_response(
        "get_item",
        {"Item": serialize_item({"PK": "WS#demo", "SK": "PLAN#CURRENT", "planId": "p000004", "basedOnEventCount": 4, "rows": [], "unmet": [], "metrics": {}})},
    )
    stubber.add_response("query", {"Count": 5})
    # 3. READY
    stubber.add_response(
        "get_item",
        {"Item": serialize_item({"PK": "WS#demo", "SK": "PLAN#CURRENT", "planId": "p000005", "basedOnEventCount": 5, "rows": [], "unmet": [], "metrics": {}})},
    )
    stubber.add_response("query", {"Count": 5})
    # 4. POST /plan/refresh
    _add_snapshot_responses(stubber, c1=5, c2=5)
    stubber.add_response("put_item", {})

    ev_get = {
        "version": "2.0",
        "rawPath": "/plan",
        "requestContext": {
            "requestId": "r1",
            "http": {"method": "GET", "path": "/plan"},
            "authorizer": {"jwt": {"claims": {"sub": "v1", "cognito:groups": ["volunteer"]}}},
        },
    }
    ev_refresh = {
        "version": "2.0",
        "rawPath": "/plan/refresh",
        "requestContext": {
            "requestId": "r2",
            "http": {"method": "POST", "path": "/plan/refresh"},
            "authorizer": {"jwt": {"claims": {"sub": "c1", "cognito:groups": ["coordinator"]}}},
        },
    }

    with stubber:
        r_empty = json.loads(handler(ev_get, ddb=ddb)["body"])["data"]
        r_updating = json.loads(handler(ev_get, ddb=ddb)["body"])["data"]
        r_ready = json.loads(handler(ev_get, ddb=ddb)["body"])["data"]
        r_refresh = json.loads(handler(ev_refresh, ddb=ddb)["body"])["data"]

    assert r_empty["status"] == "EMPTY"
    assert r_updating["status"] == "UPDATING"
    assert r_ready["status"] == "READY"
    assert r_refresh["status"] == "READY"
    assert r_refresh["planId"] == "p000005"
