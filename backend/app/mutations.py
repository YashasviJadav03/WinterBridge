"""Transactional DynamoDB mutations for WinterBridge."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from botocore.exceptions import ClientError

from app.auth import Actor
from app.store import (
    get_item,
    get_table_name,
    get_workspace_pk,
    new_ulid,
    query_prefix,
    serialize_item,
)
from app.validate import ApiError


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def build_event_put(
    event_type: str,
    actor_sub: str,
    entity_id: str,
    data: dict[str, Any],
    created_at: str | None = None,
) -> dict[str, Any]:
    """Build a TransactWriteItems Put action for an immutable EVENT# item."""
    event_id = new_ulid()
    ts = created_at or utc_now_iso()
    item = {
        "PK": get_workspace_pk(),
        "SK": f"EVENT#{event_id}",
        "eventId": event_id,
        "type": event_type,
        "actor": actor_sub,
        "entityId": entity_id,
        "data": data,
        "createdAt": ts,
    }
    return {
        "Put": {
            "TableName": get_table_name(),
            "Item": serialize_item(item),
            "ConditionExpression": "attribute_not_exists(#pk)",
            "ExpressionAttributeNames": {"#pk": "PK"},
        }
    }


def _run_transaction(ddb: Any, transact_items: list[dict[str, Any]], conflict_code: str = "VERSION_CONFLICT") -> None:
    try:
        ddb.transact_write_items(TransactItems=transact_items)
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "")
        if code == "TransactionCanceledException":
            raise ApiError(409, conflict_code, "Transaction conflicted with current state.")
        if code in ("ProvisionedThroughputExceededException", "ThrottlingException", "RequestLimitExceeded"):
            raise ApiError(503, "RETRY_LATER", "Service busy. Try again.")
        raise


def create_center(
    ddb: Any,
    actor: Actor,
    name: str,
    lat: Decimal,
    lon: Decimal,
) -> dict[str, Any]:
    existing = query_prefix(ddb, "CENTER#", consistent=True)
    if len(existing) >= 20:
        raise ApiError(400, "VALIDATION", "Demo cap of 20 centres reached.")

    center_id = f"c{len(existing) + 1:02d}"
    now = utc_now_iso()
    table = get_table_name()
    pk = get_workspace_pk()

    center_item = {
        "PK": pk,
        "SK": f"CENTER#{center_id}",
        "id": center_id,
        "name": name,
        "lat": lat,
        "lon": lon,
        "active": True,
        "createdAt": now,
    }
    tx = [
        {
            "Put": {
                "TableName": table,
                "Item": serialize_item(center_item),
                "ConditionExpression": "attribute_not_exists(#pk)",
                "ExpressionAttributeNames": {"#pk": "PK"},
            }
        },
        build_event_put(
            "CenterCreated",
            actor.sub,
            center_id,
            {"id": center_id, "name": name},
            created_at=now,
        ),
    ]
    _run_transaction(ddb, tx, conflict_code="VERSION_CONFLICT")
    return center_item


def add_stock(
    ddb: Any,
    actor: Actor,
    center_id: str,
    item: str,
    quantity: int,
) -> dict[str, Any]:
    center = get_item(ddb, f"CENTER#{center_id}", consistent=True)
    if not center:
        raise ApiError(404, "NOT_FOUND", f"Centre {center_id} not found.")

    now = utc_now_iso()
    table = get_table_name()
    pk = get_workspace_pk()
    sk = f"STOCK#{center_id}#{item}"

    tx = [
        {
            "Update": {
                "TableName": table,
                "Key": serialize_item({"PK": pk, "SK": sk}),
                "UpdateExpression": (
                    "SET #centerId = :cid, #item = :item, "
                    "#received = if_not_exists(#received, :zero) + :qty, "
                    "#available = if_not_exists(#available, :zero) + :qty, "
                    "#reserved = if_not_exists(#reserved, :zero), "
                    "#inTransit = if_not_exists(#inTransit, :zero), "
                    "#delivered = if_not_exists(#delivered, :zero)"
                ),
                "ExpressionAttributeNames": {
                    "#centerId": "centerId",
                    "#item": "item",
                    "#received": "received",
                    "#available": "available",
                    "#reserved": "reserved",
                    "#inTransit": "inTransit",
                    "#delivered": "delivered",
                },
                "ExpressionAttributeValues": serialize_item(
                    {":cid": center_id, ":item": item, ":qty": quantity, ":zero": 0}
                ),
            }
        },
        build_event_put(
            "StockAdded",
            actor.sub,
            f"{center_id}#{item}",
            {"centerId": center_id, "item": item, "quantity": quantity},
            created_at=now,
        ),
    ]
    _run_transaction(ddb, tx, conflict_code="STOCK_CONFLICT")
    updated = get_item(ddb, sk, consistent=True)
    assert updated is not None
    return updated


def create_shelter(
    ddb: Any,
    actor: Actor,
    name: str,
    lat: Decimal,
    lon: Decimal,
) -> dict[str, Any]:
    existing = query_prefix(ddb, "SHELTER#", consistent=True)
    if len(existing) >= 20:
        raise ApiError(400, "VALIDATION", "Demo cap of 20 shelters reached.")

    shelter_id = f"s{len(existing) + 1:02d}"
    now = utc_now_iso()
    table = get_table_name()
    pk = get_workspace_pk()

    shelter_item = {
        "PK": pk,
        "SK": f"SHELTER#{shelter_id}",
        "id": shelter_id,
        "name": name,
        "lat": lat,
        "lon": lon,
        "active": True,
        "createdAt": now,
    }
    tx = [
        {
            "Put": {
                "TableName": table,
                "Item": serialize_item(shelter_item),
                "ConditionExpression": "attribute_not_exists(#pk)",
                "ExpressionAttributeNames": {"#pk": "PK"},
            }
        },
        build_event_put(
            "ShelterCreated",
            actor.sub,
            shelter_id,
            {"id": shelter_id, "name": name},
            created_at=now,
        ),
    ]
    _run_transaction(ddb, tx, conflict_code="VERSION_CONFLICT")
    return shelter_item


def upsert_request(
    ddb: Any,
    actor: Actor,
    shelter_id: str,
    item: str,
    requested: int,
    priority: int,
    expected_version: int,
) -> dict[str, Any]:
    shelter = get_item(ddb, f"SHELTER#{shelter_id}", consistent=True)
    if not shelter:
        raise ApiError(404, "NOT_FOUND", f"Shelter {shelter_id} not found.")

    sk = f"REQ#{shelter_id}#{item}"
    existing = get_item(ddb, sk, consistent=True)
    now = utc_now_iso()
    table = get_table_name()
    pk = get_workspace_pk()

    if expected_version == 0:
        if existing is not None:
            raise ApiError(409, "VERSION_CONFLICT", "Request already exists.")
        req_item = {
            "PK": pk,
            "SK": sk,
            "shelterId": shelter_id,
            "item": item,
            "requested": requested,
            "committed": 0,
            "delivered": 0,
            "outstanding": requested,
            "priority": priority,
            "createdAt": now,
            "version": 1,
        }
        tx = [
            {
                "Put": {
                    "TableName": table,
                    "Item": serialize_item(req_item),
                    "ConditionExpression": "attribute_not_exists(#pk)",
                    "ExpressionAttributeNames": {"#pk": "PK"},
                }
            },
            build_event_put(
                "DemandUpdated",
                actor.sub,
                f"{shelter_id}#{item}",
                {"shelterId": shelter_id, "item": item, "requested": requested, "priority": priority},
                created_at=now,
            ),
        ]
        _run_transaction(ddb, tx, conflict_code="VERSION_CONFLICT")
        return req_item

    if existing is None:
        raise ApiError(404, "NOT_FOUND", f"Request {shelter_id}#{item} not found.")
    if int(existing["version"]) != expected_version:
        raise ApiError(409, "VERSION_CONFLICT", "Request version mismatch.")

    committed = int(existing["committed"])
    delivered = int(existing["delivered"])
    if requested < delivered:
        raise ApiError(409, "BELOW_DELIVERED", "Requested quantity cannot be below delivered units.")

    if requested < committed + delivered:
        raise ApiError(
            409,
            "NEEDS_REDIRECT",
            "Demand cut below commitments will be handled with release/redirect in Phase 5.",
        )

    new_outstanding = requested - committed - delivered
    tx = [
        {
            "Update": {
                "TableName": table,
                "Key": serialize_item({"PK": pk, "SK": sk}),
                "UpdateExpression": (
                    "SET #requested = :req, #priority = :prio, "
                    "#outstanding = :out, #version = #version + :one"
                ),
                "ConditionExpression": "#version = :expected",
                "ExpressionAttributeNames": {
                    "#requested": "requested",
                    "#priority": "priority",
                    "#outstanding": "outstanding",
                    "#version": "version",
                },
                "ExpressionAttributeValues": serialize_item(
                    {
                        ":req": requested,
                        ":prio": priority,
                        ":out": new_outstanding,
                        ":one": 1,
                        ":expected": expected_version,
                    }
                ),
            }
        },
        build_event_put(
            "DemandUpdated",
            actor.sub,
            f"{shelter_id}#{item}",
            {"shelterId": shelter_id, "item": item, "requested": requested, "priority": priority},
            created_at=now,
        ),
    ]
    _run_transaction(ddb, tx, conflict_code="VERSION_CONFLICT")
    updated = get_item(ddb, sk, consistent=True)
    assert updated is not None
    return updated
