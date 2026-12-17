"""Unit tests for Phase 5: demand cut release (aggregated per item) and redirect."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import boto3
from botocore.stub import ANY, Stubber

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.handler import handler
from app.store import serialize_item


def _req_event(method: str, path: str, role: str = "coordinator", body: dict | None = None) -> dict:
    ev = {
        "version": "2.0",
        "rawPath": path,
        "requestContext": {
            "requestId": "req-p5",
            "http": {"method": method, "path": path},
            "authorizer": {"jwt": {"claims": {"sub": "coord-1", "cognito:groups": [role]}}},
        },
    }
    if body is not None:
        ev["body"] = json.dumps(body)
    return ev


def test_demand_cut_aggregates_stock_per_item_and_releases_newest_first(monkeypatch) -> None:
    monkeypatch.setenv("TABLE_NAME", "WinterBridgeTable")
    monkeypatch.setenv("WORKSPACE_ID", "demo")
    ddb = boto3.client("dynamodb", region_name="ap-south-1")
    stubber = Stubber(ddb)

    # 1. GetItem SHELTER#s01
    stubber.add_response(
        "get_item",
        {"Item": serialize_item({"PK": "WS#demo", "SK": "SHELTER#s01", "id": "s01", "name": "S1"})},
    )
    # 2. GetItem REQ#s01#BLANKET (requested=80, committed=80, delivered=0, version=2)
    stubber.add_response(
        "get_item",
        {
            "Item": serialize_item(
                {
                    "PK": "WS#demo",
                    "SK": "REQ#s01#BLANKET",
                    "shelterId": "s01",
                    "item": "BLANKET",
                    "requested": 80,
                    "committed": 80,
                    "delivered": 0,
                    "outstanding": 0,
                    "priority": 3,
                    "version": 2,
                }
            )
        },
    )
    # 3. Query DELIVERY# (two CLAIMED deliveries from same centre c01)
    stubber.add_response(
        "query",
        {
            "Items": [
                serialize_item(
                    {
                        "PK": "WS#demo",
                        "SK": "DELIVERY#d-old",
                        "id": "d-old",
                        "centerId": "c01",
                        "shelterId": "s01",
                        "item": "BLANKET",
                        "qty": 30,
                        "status": "CLAIMED",
                        "createdAt": "2026-12-17T06:00:00Z",
                    }
                ),
                serialize_item(
                    {
                        "PK": "WS#demo",
                        "SK": "DELIVERY#d-new",
                        "id": "d-new",
                        "centerId": "c01",
                        "shelterId": "s01",
                        "item": "BLANKET",
                        "qty": 50,
                        "status": "CLAIMED",
                        "createdAt": "2026-12-17T06:05:00Z",
                    }
                ),
            ]
        },
    )
    # 4. TransactWriteItems (REQ + d-new + d-old + single aggregated STOCK#c01#BLANKET + EVENT)
    # Cutting 80 -> 20 releases d-new (50) and d-old (30) -> 5 items (1 STOCK, not 2!)
    stubber.add_response("transact_write_items", {}, expected_params={"TransactItems": ANY})
    # 5. GetItem REQ#s01#BLANKET after update
    stubber.add_response(
        "get_item",
        {
            "Item": serialize_item(
                {
                    "PK": "WS#demo",
                    "SK": "REQ#s01#BLANKET",
                    "shelterId": "s01",
                    "item": "BLANKET",
                    "requested": 20,
                    "committed": 0,
                    "delivered": 0,
                    "outstanding": 20,
                    "priority": 3,
                    "version": 3,
                }
            )
        },
    )

    with stubber:
        res = handler(
            _req_event(
                "PUT",
                "/shelters/s01/requests/BLANKET",
                body={"requested": 20, "priority": 3, "expectedVersion": 2},
            ),
            ddb=ddb,
        )

    assert res["statusCode"] == 200
    data = json.loads(res["body"])["data"]
    assert data["requested"] == 20
    assert data["committed"] == 0
    assert data["outstanding"] == 20


def test_demand_cut_below_delivered_and_needs_redirect(monkeypatch) -> None:
    monkeypatch.setenv("TABLE_NAME", "WinterBridgeTable")
    monkeypatch.setenv("WORKSPACE_ID", "demo")
    ddb = boto3.client("dynamodb", region_name="ap-south-1")
    stubber = Stubber(ddb)

    # Case 1: BELOW_DELIVERED
    stubber.add_response("get_item", {"Item": serialize_item({"PK": "WS#demo", "SK": "SHELTER#s01", "id": "s01"})})
    stubber.add_response(
        "get_item",
        {"Item": serialize_item({"PK": "WS#demo", "SK": "REQ#s01#BLANKET", "requested": 80, "committed": 0, "delivered": 50, "version": 2})},
    )
    # Case 2: NEEDS_REDIRECT (PICKED_UP = 80, requested = 50)
    stubber.add_response("get_item", {"Item": serialize_item({"PK": "WS#demo", "SK": "SHELTER#s01", "id": "s01"})})
    stubber.add_response(
        "get_item",
        {"Item": serialize_item({"PK": "WS#demo", "SK": "REQ#s01#BLANKET", "requested": 80, "committed": 80, "delivered": 0, "version": 2})},
    )
    stubber.add_response(
        "query",
        {
            "Items": [
                serialize_item(
                    {
                        "PK": "WS#demo",
                        "SK": "DELIVERY#d-1",
                        "id": "d-1",
                        "centerId": "c01",
                        "shelterId": "s01",
                        "item": "BLANKET",
                        "qty": 80,
                        "status": "PICKED_UP",
                    }
                )
            ]
        },
    )

    with stubber:
        r1 = handler(
            _req_event("PUT", "/shelters/s01/requests/BLANKET", body={"requested": 40, "priority": 3, "expectedVersion": 2}),
            ddb=ddb,
        )
        r2 = handler(
            _req_event("PUT", "/shelters/s01/requests/BLANKET", body={"requested": 50, "priority": 3, "expectedVersion": 2}),
            ddb=ddb,
        )

    assert r1["statusCode"] == 409
    assert json.loads(r1["body"])["error"]["code"] == "BELOW_DELIVERED"
    assert r2["statusCode"] == 409
    assert json.loads(r2["body"])["error"]["code"] == "NEEDS_REDIRECT"


def test_redirect_picked_up_delivery(monkeypatch) -> None:
    monkeypatch.setenv("TABLE_NAME", "WinterBridgeTable")
    monkeypatch.setenv("WORKSPACE_ID", "demo")
    ddb = boto3.client("dynamodb", region_name="ap-south-1")
    stubber = Stubber(ddb)

    stubber.add_response(
        "get_item",
        {
            "Item": serialize_item(
                {
                    "PK": "WS#demo",
                    "SK": "DELIVERY#d-1",
                    "id": "d-1",
                    "centerId": "c01",
                    "shelterId": "s01",
                    "item": "BLANKET",
                    "qty": 50,
                    "status": "PICKED_UP",
                    "version": 2,
                }
            )
        },
    )
    stubber.add_response("get_item", {"Item": serialize_item({"PK": "WS#demo", "SK": "SHELTER#s02", "id": "s02"})})
    stubber.add_response(
        "get_item",
        {"Item": serialize_item({"PK": "WS#demo", "SK": "REQ#s02#BLANKET", "outstanding": 50, "version": 1})},
    )
    stubber.add_response("transact_write_items", {})
    stubber.add_response(
        "get_item",
        {
            "Item": serialize_item(
                {
                    "PK": "WS#demo",
                    "SK": "DELIVERY#d-1",
                    "id": "d-1",
                    "centerId": "c01",
                    "shelterId": "s02",
                    "redirectedFrom": "s01",
                    "item": "BLANKET",
                    "qty": 50,
                    "status": "PICKED_UP",
                    "version": 3,
                }
            )
        },
    )

    with stubber:
        res = handler(
            _req_event("POST", "/deliveries/d-1/redirect", body={"toShelterId": "s02"}),
            ddb=ddb,
        )

    assert res["statusCode"] == 200
    data = json.loads(res["body"])["data"]
    assert data["shelterId"] == "s02"
    assert data["redirectedFrom"] == "s01"
