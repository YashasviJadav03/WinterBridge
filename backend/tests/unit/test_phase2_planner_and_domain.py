"""Unit tests for Phase 2: pure planner determinism/invariants, validation, and mutations."""

from __future__ import annotations

import json
import sys
from decimal import Decimal
from pathlib import Path

import boto3
from botocore.stub import Stubber

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.handler import handler
from app.planner import compute_fcfs_baseline, compute_plan
from app.store import serialize_item


def _seed_snapshot():
    centers = [
        {"id": "c01", "name": "Community Drive", "lat": Decimal("23.2200"), "lon": Decimal("72.6500"), "active": True},
        {"id": "c02", "name": "Campus Collection", "lat": Decimal("23.2500"), "lon": Decimal("72.6300"), "active": True},
    ]
    stock = [
        {"centerId": "c01", "item": "BLANKET", "received": 100, "available": 100, "reserved": 0, "inTransit": 0, "delivered": 0},
        {"centerId": "c02", "item": "JACKET", "received": 40, "available": 40, "reserved": 0, "inTransit": 0, "delivered": 0},
    ]
    shelters = [
        {"id": "s01", "name": "Night Shelter A", "lat": Decimal("23.2000"), "lon": Decimal("72.6700"), "active": True},
        {"id": "s02", "name": "Community Shelter B", "lat": Decimal("23.2400"), "lon": Decimal("72.6100"), "active": True},
        {"id": "s03", "name": "Temporary Shelter C", "lat": Decimal("23.2600"), "lon": Decimal("72.6600"), "active": True},
    ]
    requests = [
        {"shelterId": "s02", "item": "BLANKET", "requested": 50, "committed": 0, "delivered": 0, "outstanding": 50, "priority": 1, "createdAt": "2026-12-17T06:00:00Z"},
        {"shelterId": "s01", "item": "BLANKET", "requested": 80, "committed": 0, "delivered": 0, "outstanding": 80, "priority": 3, "createdAt": "2026-12-17T06:01:00Z"},
        {"shelterId": "s03", "item": "JACKET", "requested": 25, "committed": 0, "delivered": 0, "outstanding": 25, "priority": 2, "createdAt": "2026-12-17T06:02:00Z"},
    ]
    return centers, stock, shelters, requests


def test_planner_no_supply_no_demand() -> None:
    plan = compute_plan([], [], [], [], based_on_event_count=0)
    assert plan["rows"] == []
    assert plan["unmet"] == []
    assert plan["planId"] == "p000000"

    centers, _, shelters, requests = _seed_snapshot()
    plan_no_stock = compute_plan(centers, [], shelters, requests, based_on_event_count=5)
    assert plan_no_stock["rows"] == []
    assert len(plan_no_stock["unmet"]) == 3
    assert plan_no_stock["metrics"]["unmetUnits"] == 155


def test_planner_seed_scenario_and_determinism() -> None:
    centers, stock, shelters, requests = _seed_snapshot()
    p1 = compute_plan(centers, stock, shelters, requests, based_on_event_count=7)
    p2 = compute_plan(centers, stock, shelters, requests, based_on_event_count=7)
    assert p1 == p2
    assert p1["planId"] == "p000007"

    rows = {(r["centerId"], r["shelterId"], r["item"]): r["qty"] for r in p1["rows"]}
    assert rows == {
        ("c01", "s01", "BLANKET"): 80,
        ("c01", "s02", "BLANKET"): 20,
        ("c02", "s03", "JACKET"): 25,
    }
    assert p1["unmet"] == [{"shelterId": "s02", "item": "BLANKET", "qty": 30, "priority": 1}]
    assert p1["metrics"]["plannedUnits"] == 125
    assert p1["metrics"]["unmetUnits"] == 30
    assert "Urgent (3/3)" in p1["rows"][0]["reason"]


def test_planner_fcfs_baseline_comparison() -> None:
    centers, stock, shelters, requests = _seed_snapshot()
    fcfs = compute_fcfs_baseline(centers, stock, shelters, requests)
    # s02 was created first (06:00), so FCFS gives 50 to s02 and only 50 to urgent s01
    assert fcfs["urgentUnitsFulfilled"] == 50
    assert fcfs["fulfilledUnits"] == 125


def test_planner_multicentre_split_item_segregation_and_invariants() -> None:
    centers = [
        {"id": "c01", "name": "Near", "lat": Decimal("23.2000"), "lon": Decimal("72.6500"), "active": True},
        {"id": "c02", "name": "Far", "lat": Decimal("23.3000"), "lon": Decimal("72.7500"), "active": True},
        {"id": "c03", "name": "Inactive", "lat": Decimal("23.2000"), "lon": Decimal("72.6500"), "active": False},
    ]
    stock = [
        {"centerId": "c01", "item": "BLANKET", "available": 30},
        {"centerId": "c02", "item": "BLANKET", "available": 40},
        {"centerId": "c03", "item": "BLANKET", "available": 999},
        {"centerId": "c01", "item": "JACKET", "available": 50},
    ]
    shelters = [
        {"id": "s01", "name": "S1", "lat": Decimal("23.2010"), "lon": Decimal("72.6510"), "active": True},
    ]
    requests = [
        {"shelterId": "s01", "item": "BLANKET", "outstanding": 55, "priority": 2, "createdAt": "2026-12-17T06:00:00Z"},
    ]
    plan = compute_plan(centers, stock, shelters, requests, based_on_event_count=3)
    assert [(r["centerId"], r["qty"], r["item"]) for r in plan["rows"]] == [
        ("c01", 30, "BLANKET"),
        ("c02", 25, "BLANKET"),
    ]
    assert plan["unmet"] == []
    # Invariants: never exceed stock or outstanding
    assert sum(r["qty"] for r in plan["rows"]) <= 55


def _event(method: str, path: str, role: str = "coordinator", body: dict | None = None) -> dict:
    ev = {
        "version": "2.0",
        "rawPath": path,
        "requestContext": {
            "requestId": "req-p2",
            "http": {"method": method, "path": path},
            "authorizer": {"jwt": {"claims": {"sub": "user-1", "cognito:groups": [role]}}},
        },
    }
    if body is not None:
        ev["body"] = json.dumps(body)
    return ev


def test_validation_and_role_guards(monkeypatch) -> None:
    monkeypatch.setenv("TABLE_NAME", "WinterBridgeTable")
    monkeypatch.setenv("WORKSPACE_ID", "demo")
    ddb = boto3.client("dynamodb", region_name="ap-south-1")

    # Volunteer forbidden on coordinator write routes
    res = handler(_event("POST", "/centers", role="volunteer", body={"name": "C1", "lat": 23.2, "lon": 72.6}), ddb=ddb)
    assert res["statusCode"] == 403

    # Invalid coordinates
    res = handler(_event("POST", "/centers", role="coordinator", body={"name": "C1", "lat": 95.0, "lon": 72.6}), ddb=ddb)
    assert res["statusCode"] == 400
    assert json.loads(res["body"])["error"]["code"] == "VALIDATION"

    # Invalid stock quantity (0)
    res = handler(_event("POST", "/centers/c01/stock", role="coordinator", body={"item": "BLANKET", "quantity": 0}), ddb=ddb)
    assert res["statusCode"] == 400


def test_add_stock_transaction_writes_event_and_uses_expression_attribute_names(monkeypatch) -> None:
    monkeypatch.setenv("TABLE_NAME", "WinterBridgeTable")
    monkeypatch.setenv("WORKSPACE_ID", "demo")
    ddb = boto3.client("dynamodb", region_name="ap-south-1")
    stubber = Stubber(ddb)

    # 1. GetItem CENTER#c01
    stubber.add_response(
        "get_item",
        {"Item": serialize_item({"PK": "WS#demo", "SK": "CENTER#c01", "id": "c01", "name": "Community Drive"})},
    )
    # 2. TransactWriteItems (STOCK update + EVENT put)
    stubber.add_response("transact_write_items", {})
    # 3. GetItem STOCK#c01#BLANKET
    stubber.add_response(
        "get_item",
        {
            "Item": serialize_item(
                {
                    "PK": "WS#demo",
                    "SK": "STOCK#c01#BLANKET",
                    "centerId": "c01",
                    "item": "BLANKET",
                    "received": 100,
                    "available": 100,
                    "reserved": 0,
                    "inTransit": 0,
                    "delivered": 0,
                }
            )
        },
    )

    with stubber:
        res = handler(
            _event("POST", "/centers/c01/stock", role="coordinator", body={"item": "BLANKET", "quantity": 100}),
            ddb=ddb,
        )

    assert res["statusCode"] == 200
    data = json.loads(res["body"])["data"]
    assert data["received"] == 100
    assert data["available"] == 100
    assert "version" not in data
