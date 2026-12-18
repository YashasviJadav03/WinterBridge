"""Unit tests for Phase 4: atomic claim, cancellation classification, retry, and lifecycle."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import boto3
from botocore.stub import Stubber

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.auth import Actor
from app.handler import handler
from app.mutations import claim_delivery, classify_claim_cancellation
from app.store import serialize_item
from app.validate import ApiError


def _plan_item(row_id: str = "c01.s01.BLANKET", qty: int = 80) -> dict:
    return serialize_item(
        {
            "PK": "WS#demo",
            "SK": "PLAN#CURRENT",
            "planId": "p000005",
            "basedOnEventCount": 5,
            "rows": [
                {
                    "rowId": row_id,
                    "centerId": "c01",
                    "shelterId": "s01",
                    "item": "BLANKET",
                    "qty": qty,
                }
            ],
            "unmet": [],
        }
    )


def test_classify_cancellation_reasons_and_precedence() -> None:
    assert classify_claim_cancellation(
        [{"Code": "None"}, {"Code": "None"}, {"Code": "ConditionalCheckFailed"}, {"Code": "None"}, {"Code": "ConditionalCheckFailed"}]
    ) == "replay"
    assert classify_claim_cancellation(
        [{"Code": "ConditionalCheckFailed"}, {"Code": "None"}, {"Code": "ConditionalCheckFailed"}]
    ) == "already"
    assert classify_claim_cancellation([{"Code": "ConditionalCheckFailed"}]) == "stock"
    assert classify_claim_cancellation([{"Code": "None"}, {"Code": "ConditionalCheckFailed"}]) == "demand"
    assert classify_claim_cancellation([{"Code": "TransactionConflict"}]) == "retry"


def test_claim_retries_on_transaction_conflict_then_succeeds(monkeypatch) -> None:
    monkeypatch.setenv("TABLE_NAME", "WinterBridgeTable")
    monkeypatch.setenv("WORKSPACE_ID", "demo")
    ddb = boto3.client("dynamodb", region_name="ap-south-1")
    stubber = Stubber(ddb)

    stubber.add_response("get_item", {})  # IDEMP miss
    stubber.add_response("get_item", {"Item": _plan_item()})  # PLAN#CURRENT
    stubber.add_client_error(
        "transact_write_items",
        service_error_code="TransactionCanceledException",
        service_message="Conflict",
        response_meta={},
        modeled_fields={"CancellationReasons": [{"Code": "TransactionConflict"}, {"Code": "None"}, {"Code": "None"}, {"Code": "None"}, {"Code": "None"}]},
    )
    stubber.add_response("transact_write_items", {})

    sleeps: list[float] = []
    actor = Actor(sub="vol-1", role="volunteer", groups=("volunteer",))
    with stubber:
        status, data, retries = claim_delivery(
            ddb, actor, "key-1", "c01.s01.BLANKET", 80, sleep_fn=sleeps.append
        )

    assert status == 201
    assert retries == 1
    assert len(sleeps) == 1
    assert data["status"] == "CLAIMED"
    assert data["qty"] == 80


def test_claim_does_not_retry_business_conflict_and_returns_409(monkeypatch) -> None:
    monkeypatch.setenv("TABLE_NAME", "WinterBridgeTable")
    monkeypatch.setenv("WORKSPACE_ID", "demo")
    ddb = boto3.client("dynamodb", region_name="ap-south-1")
    stubber = Stubber(ddb)

    stubber.add_response("get_item", {})  # IDEMP miss
    stubber.add_response("get_item", {"Item": _plan_item()})
    stubber.add_client_error(
        "transact_write_items",
        service_error_code="TransactionCanceledException",
        service_message="Already claimed",
        modeled_fields={"CancellationReasons": [{"Code": "None"}, {"Code": "None"}, {"Code": "ConditionalCheckFailed"}]},
    )

    actor = Actor(sub="vol-2", role="volunteer", groups=("volunteer",))
    with stubber:
        try:
            claim_delivery(ddb, actor, "key-2", "c01.s01.BLANKET", 80, sleep_fn=lambda _: None)
            assert False, "Expected ApiError"
        except ApiError as exc:
            assert exc.status_code == 409
            assert exc.code == "ALREADY_CLAIMED"


def test_claim_idempotent_replay_and_mismatch(monkeypatch) -> None:
    monkeypatch.setenv("TABLE_NAME", "WinterBridgeTable")
    monkeypatch.setenv("WORKSPACE_ID", "demo")
    ddb = boto3.client("dynamodb", region_name="ap-south-1")
    stubber = Stubber(ddb)

    from app.mutations import _claim_request_hash

    stored = serialize_item(
        {
            "PK": "WS#demo",
            "SK": "IDEMP#vol-1#key-1",
            "requestHash": _claim_request_hash("c01.s01.BLANKET", 80),
            "result": {"id": "d-1234567890ab", "status": "CLAIMED", "qty": 80},
            "expiresAt": 9999999999,
        }
    )
    stubber.add_response("get_item", {"Item": stored})
    stubber.add_response("get_item", {"Item": stored})

    actor = Actor(sub="vol-1", role="volunteer", groups=("volunteer",))
    with stubber:
        st, res, _ = claim_delivery(ddb, actor, "key-1", "c01.s01.BLANKET", 80)
        assert st == 200
        assert res["id"] == "d-1234567890ab"

        try:
            claim_delivery(ddb, actor, "key-1", "c01.s01.BLANKET", 50)
            assert False, "Expected IDEMPOTENCY_MISMATCH"
        except ApiError as exc:
            assert exc.status_code == 409
            assert exc.code == "IDEMPOTENCY_MISMATCH"


def test_lifecycle_pickup_complete_cancel_and_ownership(monkeypatch) -> None:
    monkeypatch.setenv("TABLE_NAME", "WinterBridgeTable")
    monkeypatch.setenv("WORKSPACE_ID", "demo")
    ddb = boto3.client("dynamodb", region_name="ap-south-1")
    stubber = Stubber(ddb)

    claimed = serialize_item(
        {
            "PK": "WS#demo",
            "SK": "DELIVERY#d-1",
            "id": "d-1",
            "centerId": "c01",
            "shelterId": "s01",
            "item": "BLANKET",
            "qty": 80,
            "volunteerSub": "vol-1",
            "status": "CLAIMED",
            "version": 1,
        }
    )
    picked = serialize_item(
        {
            "PK": "WS#demo",
            "SK": "DELIVERY#d-1",
            "id": "d-1",
            "centerId": "c01",
            "shelterId": "s01",
            "item": "BLANKET",
            "qty": 80,
            "volunteerSub": "vol-1",
            "status": "PICKED_UP",
            "version": 2,
        }
    )

    # 1. Volunteer 2 forbidden on pickup
    stubber.add_response("get_item", {"Item": claimed})
    # 2. Volunteer 1 repeat pickup on already PICKED_UP -> 200 idempotent
    stubber.add_response("get_item", {"Item": picked})
    # 3. Volunteer 1 cancel on PICKED_UP -> 409 STATE_CONFLICT
    stubber.add_response("get_item", {"Item": picked})

    def ev(path: str, sub: str) -> dict:
        return {
            "version": "2.0",
            "rawPath": path,
            "requestContext": {
                "requestId": "r-p4",
                "http": {"method": "POST", "path": path},
                "authorizer": {"jwt": {"claims": {"sub": sub, "cognito:groups": ["volunteer"]}}},
            },
        }

    with stubber:
        r_forbid = handler(ev("/deliveries/d-1/pickup", "vol-2"), ddb=ddb)
        r_repeat = handler(ev("/deliveries/d-1/pickup", "vol-1"), ddb=ddb)
        r_cancel_picked = handler(ev("/deliveries/d-1/cancel", "vol-1"), ddb=ddb)

    assert r_forbid["statusCode"] == 403
    assert r_repeat["statusCode"] == 200
    assert json.loads(r_repeat["body"])["data"]["status"] == "PICKED_UP"
    assert r_cancel_picked["statusCode"] == 409
    assert json.loads(r_cancel_picked["body"])["error"]["code"] == "STATE_CONFLICT"


def test_claim_retries_exhausted_returns_409_if_delivery_exists(monkeypatch) -> None:
    monkeypatch.setenv("TABLE_NAME", "WinterBridgeTable")
    monkeypatch.setenv("WORKSPACE_ID", "demo")
    ddb = boto3.client("dynamodb", region_name="ap-southeast-2")
    stubber = Stubber(ddb)

    stubber.add_response("get_item", {})  # IDEMP miss
    stubber.add_response("get_item", {"Item": _plan_item()})
    for _ in range(4):
        stubber.add_client_error(
            "transact_write_items",
            service_error_code="TransactionCanceledException",
            service_message="Conflict",
            modeled_fields={"CancellationReasons": [{"Code": "TransactionConflict"}]},
        )
    stubber.add_response(
        "get_item",
        {"Item": serialize_item({"PK": "WS#demo", "SK": "DELIVERY#d-123", "id": "d-123", "status": "CLAIMED"})},
    )

    actor = Actor(sub="vol-2", role="volunteer", groups=("volunteer",))
    with stubber:
        try:
            claim_delivery(ddb, actor, "key-exhaust", "c01.s01.BLANKET", 80, sleep_fn=lambda _: None)
            assert False, "Expected 409 ALREADY_CLAIMED"
        except ApiError as exc:
            assert exc.status_code == 409
            assert exc.code == "ALREADY_CLAIMED"


def test_viewer_role_read_only_enforcement(monkeypatch) -> None:
    monkeypatch.setenv("TABLE_NAME", "WinterBridgeTable")
    monkeypatch.setenv("WORKSPACE_ID", "demo")
    ddb = boto3.client("dynamodb", region_name="ap-southeast-2")
    stubber = Stubber(ddb)
    stubber.add_response("query", {"Items": []})
    stubber.add_response("query", {"Items": []})

    ev_get = {
        "version": "2.0",
        "rawPath": "/centers",
        "requestContext": {
            "requestId": "r-v1",
            "http": {"method": "GET", "path": "/centers"},
            "authorizer": {"jwt": {"claims": {"sub": "viewer-1", "cognito:groups": ["viewer"]}}},
        },
    }
    ev_post = {
        "version": "2.0",
        "rawPath": "/centers",
        "body": json.dumps({"name": "C", "lat": 23.2, "lon": 72.6}),
        "requestContext": {
            "requestId": "r-v2",
            "http": {"method": "POST", "path": "/centers"},
            "authorizer": {"jwt": {"claims": {"sub": "viewer-1", "cognito:groups": ["viewer"]}}},
        },
    }

    with stubber:
        r_get = handler(ev_get, ddb=ddb)
        r_post = handler(ev_post, ddb=ddb)

    assert r_get["statusCode"] == 200
    assert r_post["statusCode"] == 403
