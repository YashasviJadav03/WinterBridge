"""Transactional DynamoDB mutations for WinterBridge."""

from __future__ import annotations

import hashlib
import random
import time
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Callable

from botocore.exceptions import ClientError

from app.auth import Actor
from app.store import (
    get_item,
    get_table_name,
    get_workspace_pk,
    new_ulid,
    query_prefix,
    serialize_item,
    to_json_safe,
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
        deliveries = query_prefix(ddb, "DELIVERY#", consistent=True)
        matching = [
            d
            for d in deliveries
            if d.get("shelterId") == shelter_id and d.get("item") == item
        ]
        claimed = sorted(
            [d for d in matching if d.get("status") == "CLAIMED"],
            key=lambda d: (str(d.get("createdAt", "")), str(d.get("id", ""))),
            reverse=True,
        )
        picked_up = [d for d in matching if d.get("status") == "PICKED_UP"]

        to_release: list[dict[str, Any]] = []
        released_qty = 0
        for d in claimed:
            if (committed - released_qty) + delivered <= requested:
                break
            to_release.append(d)
            released_qty += int(d["qty"])

        if (committed - released_qty) + delivered > requested:
            raise ApiError(
                409,
                "NEEDS_REDIRECT",
                "Some goods are already on the way. Redirect them first.",
                details={
                    "deliveries": [
                        {"id": d["id"], "qty": int(d["qty"]), "centerId": d["centerId"]}
                        for d in picked_up
                    ]
                },
            )

        if len(to_release) > 20:
            raise ApiError(
                409,
                "TOO_MANY_RELEASES",
                "More than 20 claimed deliveries would need to be released.",
            )

        new_committed = committed - released_qty
        new_outstanding = requested - new_committed - delivered

        # Aggregate stock deltas per (centerId, item) so no STOCK item appears twice
        stock_deltas: dict[str, int] = {}
        for d in to_release:
            cid = str(d["centerId"])
            stock_deltas[cid] = stock_deltas.get(cid, 0) + int(d["qty"])

        tx = [
            {
                "Update": {
                    "TableName": table,
                    "Key": serialize_item({"PK": pk, "SK": sk}),
                    "UpdateExpression": (
                        "SET #requested = :req, #priority = :prio, "
                        "#committed = #committed - :relQty, #outstanding = :out, "
                        "#version = #version + :one"
                    ),
                    "ConditionExpression": "#version = :expected AND #committed >= :relQty",
                    "ExpressionAttributeNames": {
                        "#requested": "requested",
                        "#priority": "priority",
                        "#committed": "committed",
                        "#outstanding": "outstanding",
                        "#version": "version",
                    },
                    "ExpressionAttributeValues": serialize_item(
                        {
                            ":req": requested,
                            ":prio": priority,
                            ":relQty": released_qty,
                            ":out": new_outstanding,
                            ":one": 1,
                            ":expected": expected_version,
                        }
                    ),
                }
            }
        ]
        for d in to_release:
            tx.append(
                {
                    "Update": {
                        "TableName": table,
                        "Key": serialize_item({"PK": pk, "SK": f"DELIVERY#{d['id']}"}),
                        "UpdateExpression": (
                            "SET #status = :cancelled, #cancelReason = :reason, "
                            "#version = #version + :one, #updatedAt = :now"
                        ),
                        "ConditionExpression": "#status = :claimed",
                        "ExpressionAttributeNames": {
                            "#status": "status",
                            "#cancelReason": "cancelReason",
                            "#version": "version",
                            "#updatedAt": "updatedAt",
                        },
                        "ExpressionAttributeValues": serialize_item(
                            {
                                ":cancelled": "CANCELLED",
                                ":reason": "DEMAND_REDUCED",
                                ":claimed": "CLAIMED",
                                ":one": 1,
                                ":now": now,
                            }
                        ),
                    }
                }
            )
        for cid, delta in sorted(stock_deltas.items()):
            tx.append(
                {
                    "Update": {
                        "TableName": table,
                        "Key": serialize_item({"PK": pk, "SK": f"STOCK#{cid}#{item}"}),
                        "UpdateExpression": "SET #reserved = #reserved - :q, #available = #available + :q",
                        "ConditionExpression": "#reserved >= :q",
                        "ExpressionAttributeNames": {"#reserved": "reserved", "#available": "available"},
                        "ExpressionAttributeValues": serialize_item({":q": delta}),
                    }
                }
            )
        tx.append(
            build_event_put(
                "DeliveriesReleased",
                actor.sub,
                f"{shelter_id}#{item}",
                {
                    "shelterId": shelter_id,
                    "item": item,
                    "requested": requested,
                    "releasedIds": [d["id"] for d in to_release],
                    "releasedQty": released_qty,
                },
                created_at=now,
            )
        )
        _run_transaction(ddb, tx, conflict_code="VERSION_CONFLICT")
        updated = get_item(ddb, sk, consistent=True)
        assert updated is not None
        return updated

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


def classify_claim_cancellation(reasons: list[dict[str, Any]]) -> str:
    """Classify TransactionCanceledException reasons for claim (order: STOCK, REQ, DELIVERY, EVENT, IDEMP)."""
    codes = [r.get("Code") for r in reasons]
    # Precedence for ConditionalCheckFailed: IDEMP (4), DELIVERY (2), STOCK (0), REQ (1)
    if len(codes) > 4 and codes[4] == "ConditionalCheckFailed":
        return "replay"
    if len(codes) > 2 and codes[2] == "ConditionalCheckFailed":
        return "already"
    if len(codes) > 0 and codes[0] == "ConditionalCheckFailed":
        return "stock"
    if len(codes) > 1 and codes[1] == "ConditionalCheckFailed":
        return "demand"
    if any(
        c in ("TransactionConflict", "ThrottlingError", "ProvisionedThroughputExceeded")
        for c in codes
    ):
        return "retry"
    return "stock"


def _claim_request_hash(row_id: str, qty: int) -> str:
    return hashlib.sha256(f"POST /deliveries/claim:{row_id}:{qty}".encode("utf-8")).hexdigest()


def _deterministic_delivery_id(plan_id: str, row_id: str) -> str:
    digest = hashlib.sha256(f"{plan_id}{row_id}".encode("utf-8")).hexdigest()
    return f"d-{digest[:12]}"


def _replay_or_conflict(idem_item: dict[str, Any], req_hash: str) -> tuple[int, dict[str, Any]]:
    if idem_item.get("requestHash") != req_hash:
        raise ApiError(409, "IDEMPOTENCY_MISMATCH", "Idempotency-Key reused with a different payload.")
    return 200, dict(idem_item["result"])


def claim_delivery(
    ddb: Any,
    actor: Actor,
    idempotency_key: str,
    row_id: str,
    qty: int,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> tuple[int, dict[str, Any], int]:
    """Atomically claim a plan row with idempotency and bounded jittered retry.

    Returns (http_status, delivery_dict, retry_count).
    """
    req_hash = _claim_request_hash(row_id, qty)
    idem_sk = f"IDEMP#{actor.sub}#{idempotency_key}"
    existing_idem = get_item(ddb, idem_sk, consistent=True)
    if existing_idem is not None:
        status, result = _replay_or_conflict(existing_idem, req_hash)
        return status, result, 0

    plan = get_item(ddb, "PLAN#CURRENT", consistent=True)
    if not plan:
        raise ApiError(409, "STALE_PLAN", "No active plan available.")
    matching_row = next(
        (r for r in plan.get("rows", []) if r.get("rowId") == row_id),
        None,
    )
    if not matching_row or int(matching_row.get("qty", 0)) != qty:
        raise ApiError(409, "STALE_PLAN", "Plan row missing or quantity changed.")

    plan_id = str(plan["planId"])
    center_id = str(matching_row["centerId"])
    shelter_id = str(matching_row["shelterId"])
    item = str(matching_row["item"])
    server_qty = int(matching_row["qty"])
    delivery_id = _deterministic_delivery_id(plan_id, row_id)
    now = utc_now_iso()
    expires_at = int(time.time()) + 7 * 86400

    delivery_result = {
        "id": delivery_id,
        "centerId": center_id,
        "shelterId": shelter_id,
        "item": item,
        "qty": server_qty,
        "volunteerSub": actor.sub,
        "status": "CLAIMED",
        "rowId": row_id,
        "planId": plan_id,
        "version": 1,
        "createdAt": now,
        "updatedAt": now,
    }

    table = get_table_name()
    pk = get_workspace_pk()
    tx = [
        # 0: STOCK
        {
            "Update": {
                "TableName": table,
                "Key": serialize_item({"PK": pk, "SK": f"STOCK#{center_id}#{item}"}),
                "UpdateExpression": "SET #available = #available - :q, #reserved = #reserved + :q",
                "ConditionExpression": "#available >= :q",
                "ExpressionAttributeNames": {"#available": "available", "#reserved": "reserved"},
                "ExpressionAttributeValues": serialize_item({":q": server_qty}),
            }
        },
        # 1: REQ
        {
            "Update": {
                "TableName": table,
                "Key": serialize_item({"PK": pk, "SK": f"REQ#{shelter_id}#{item}"}),
                "UpdateExpression": (
                    "SET #committed = #committed + :q, "
                    "#outstanding = #outstanding - :q, "
                    "#version = #version + :one"
                ),
                "ConditionExpression": "#outstanding >= :q",
                "ExpressionAttributeNames": {
                    "#committed": "committed",
                    "#outstanding": "outstanding",
                    "#version": "version",
                },
                "ExpressionAttributeValues": serialize_item({":q": server_qty, ":one": 1}),
            }
        },
        # 2: DELIVERY
        {
            "Put": {
                "TableName": table,
                "Item": serialize_item({"PK": pk, "SK": f"DELIVERY#{delivery_id}", **delivery_result}),
                "ConditionExpression": "attribute_not_exists(#pk)",
                "ExpressionAttributeNames": {"#pk": "PK"},
            }
        },
        # 3: EVENT
        build_event_put(
            "StockReserved",
            actor.sub,
            delivery_id,
            {
                "deliveryId": delivery_id,
                "centerId": center_id,
                "shelterId": shelter_id,
                "item": item,
                "qty": server_qty,
                "planId": plan_id,
                "rowId": row_id,
            },
            created_at=now,
        ),
        # 4: IDEMP
        {
            "Put": {
                "TableName": table,
                "Item": serialize_item(
                    {
                        "PK": pk,
                        "SK": idem_sk,
                        "requestHash": req_hash,
                        "result": to_json_safe(delivery_result),
                        "expiresAt": expires_at,
                    }
                ),
                "ConditionExpression": "attribute_not_exists(#pk)",
                "ExpressionAttributeNames": {"#pk": "PK"},
            }
        },
    ]

    retries = 0
    for attempt in range(4):
        try:
            ddb.transact_write_items(TransactItems=tx)
            return 201, delivery_result, retries
        except ClientError as exc:
            err_code = exc.response.get("Error", {}).get("Code", "")
            if err_code in ("ProvisionedThroughputExceededException", "ThrottlingException", "RequestLimitExceeded"):
                if attempt < 3:
                    retries += 1
                    sleep_fn(random.uniform(0.0, min(0.4, 0.025 * (2**attempt))))
                    continue
                raise ApiError(503, "RETRY_LATER", "Busy right now. Try again.")
            if err_code != "TransactionCanceledException":
                raise
            reasons = exc.response.get("CancellationReasons", [])
            kind = classify_claim_cancellation(reasons)
            if kind == "replay":
                replayed = get_item(ddb, idem_sk, consistent=True)
                if replayed is None:
                    raise ApiError(409, "ALREADY_CLAIMED", "Claim already processed.")
                status, result = _replay_or_conflict(replayed, req_hash)
                return status, result, retries
            if kind == "already":
                raise ApiError(409, "ALREADY_CLAIMED", "This plan row was already claimed.")
            if kind == "stock":
                raise ApiError(409, "STOCK_CONFLICT", "Not enough available stock now.")
            if kind == "demand":
                raise ApiError(409, "DEMAND_CONFLICT", "Shelter outstanding demand changed.")
            if attempt < 3:
                retries += 1
                sleep_fn(random.uniform(0.0, min(0.4, 0.025 * (2**attempt))))
                continue
            existing_delivery = get_item(ddb, f"DELIVERY#{delivery_id}", consistent=True)
            if existing_delivery is not None:
                raise ApiError(409, "ALREADY_CLAIMED", "This plan row was already claimed.")
            raise ApiError(503, "RETRY_LATER", "Busy right now. Try again.")

    existing_delivery = get_item(ddb, f"DELIVERY#{delivery_id}", consistent=True)
    if existing_delivery is not None:
        raise ApiError(409, "ALREADY_CLAIMED", "This plan row was already claimed.")
    raise ApiError(503, "RETRY_LATER", "Busy right now. Try again.")


def _get_owned_delivery(ddb: Any, actor: Actor, delivery_id: str) -> dict[str, Any]:
    delivery = get_item(ddb, f"DELIVERY#{delivery_id}", consistent=True)
    if not delivery:
        raise ApiError(404, "NOT_FOUND", f"Delivery {delivery_id} not found.")
    if delivery.get("volunteerSub") != actor.sub:
        raise ApiError(403, "FORBIDDEN", "Delivery belongs to another volunteer.")
    return delivery


def pickup_delivery(ddb: Any, actor: Actor, delivery_id: str) -> dict[str, Any]:
    delivery = _get_owned_delivery(ddb, actor, delivery_id)
    if delivery["status"] == "PICKED_UP":
        return delivery
    if delivery["status"] != "CLAIMED":
        raise ApiError(409, "STATE_CONFLICT", f"Cannot pick up delivery in state {delivery['status']}.")

    qty = int(delivery["qty"])
    center_id = str(delivery["centerId"])
    item = str(delivery["item"])
    now = utc_now_iso()
    table = get_table_name()
    pk = get_workspace_pk()

    tx = [
        {
            "Update": {
                "TableName": table,
                "Key": serialize_item({"PK": pk, "SK": f"DELIVERY#{delivery_id}"}),
                "UpdateExpression": "SET #status = :picked, #version = #version + :one, #updatedAt = :now",
                "ConditionExpression": "#status = :claimed AND #vol = :sub",
                "ExpressionAttributeNames": {
                    "#status": "status",
                    "#version": "version",
                    "#updatedAt": "updatedAt",
                    "#vol": "volunteerSub",
                },
                "ExpressionAttributeValues": serialize_item(
                    {":picked": "PICKED_UP", ":claimed": "CLAIMED", ":sub": actor.sub, ":one": 1, ":now": now}
                ),
            }
        },
        {
            "Update": {
                "TableName": table,
                "Key": serialize_item({"PK": pk, "SK": f"STOCK#{center_id}#{item}"}),
                "UpdateExpression": "SET #reserved = #reserved - :q, #inTransit = #inTransit + :q",
                "ConditionExpression": "#reserved >= :q",
                "ExpressionAttributeNames": {"#reserved": "reserved", "#inTransit": "inTransit"},
                "ExpressionAttributeValues": serialize_item({":q": qty}),
            }
        },
        build_event_put(
            "DeliveryPickedUp",
            actor.sub,
            delivery_id,
            {"deliveryId": delivery_id, "centerId": center_id, "item": item, "qty": qty},
            created_at=now,
        ),
    ]
    _run_transaction(ddb, tx, conflict_code="STATE_CONFLICT")
    updated = get_item(ddb, f"DELIVERY#{delivery_id}", consistent=True)
    assert updated is not None
    return updated


def complete_delivery(ddb: Any, actor: Actor, delivery_id: str) -> dict[str, Any]:
    delivery = _get_owned_delivery(ddb, actor, delivery_id)
    if delivery["status"] == "DELIVERED":
        return delivery
    if delivery["status"] != "PICKED_UP":
        raise ApiError(409, "STATE_CONFLICT", f"Cannot complete delivery in state {delivery['status']}.")

    qty = int(delivery["qty"])
    center_id = str(delivery["centerId"])
    shelter_id = str(delivery["shelterId"])
    item = str(delivery["item"])
    now = utc_now_iso()
    table = get_table_name()
    pk = get_workspace_pk()

    tx = [
        {
            "Update": {
                "TableName": table,
                "Key": serialize_item({"PK": pk, "SK": f"DELIVERY#{delivery_id}"}),
                "UpdateExpression": "SET #status = :delivered, #version = #version + :one, #updatedAt = :now",
                "ConditionExpression": "#status = :picked AND #vol = :sub",
                "ExpressionAttributeNames": {
                    "#status": "status",
                    "#version": "version",
                    "#updatedAt": "updatedAt",
                    "#vol": "volunteerSub",
                },
                "ExpressionAttributeValues": serialize_item(
                    {":delivered": "DELIVERED", ":picked": "PICKED_UP", ":sub": actor.sub, ":one": 1, ":now": now}
                ),
            }
        },
        {
            "Update": {
                "TableName": table,
                "Key": serialize_item({"PK": pk, "SK": f"STOCK#{center_id}#{item}"}),
                "UpdateExpression": "SET #inTransit = #inTransit - :q, #delivered = #delivered + :q",
                "ConditionExpression": "#inTransit >= :q",
                "ExpressionAttributeNames": {"#inTransit": "inTransit", "#delivered": "delivered"},
                "ExpressionAttributeValues": serialize_item({":q": qty}),
            }
        },
        {
            "Update": {
                "TableName": table,
                "Key": serialize_item({"PK": pk, "SK": f"REQ#{shelter_id}#{item}"}),
                "UpdateExpression": (
                    "SET #committed = #committed - :q, #delivered = #delivered + :q, #version = #version + :one"
                ),
                "ConditionExpression": "#committed >= :q",
                "ExpressionAttributeNames": {
                    "#committed": "committed",
                    "#delivered": "delivered",
                    "#version": "version",
                },
                "ExpressionAttributeValues": serialize_item({":q": qty, ":one": 1}),
            }
        },
        build_event_put(
            "DeliveryCompleted",
            actor.sub,
            delivery_id,
            {"deliveryId": delivery_id, "shelterId": shelter_id, "item": item, "qty": qty},
            created_at=now,
        ),
    ]
    _run_transaction(ddb, tx, conflict_code="STATE_CONFLICT")
    updated = get_item(ddb, f"DELIVERY#{delivery_id}", consistent=True)
    assert updated is not None
    return updated


def cancel_delivery(
    ddb: Any, actor: Actor, delivery_id: str, reason: str = "VOLUNTEER_CANCELLED"
) -> dict[str, Any]:
    delivery = _get_owned_delivery(ddb, actor, delivery_id)
    if delivery["status"] == "CANCELLED":
        return delivery
    if delivery["status"] != "CLAIMED":
        raise ApiError(409, "STATE_CONFLICT", f"Cannot cancel delivery in state {delivery['status']}.")

    qty = int(delivery["qty"])
    center_id = str(delivery["centerId"])
    shelter_id = str(delivery["shelterId"])
    item = str(delivery["item"])
    now = utc_now_iso()
    table = get_table_name()
    pk = get_workspace_pk()

    tx = [
        {
            "Update": {
                "TableName": table,
                "Key": serialize_item({"PK": pk, "SK": f"DELIVERY#{delivery_id}"}),
                "UpdateExpression": (
                    "SET #status = :cancelled, #cancelReason = :reason, "
                    "#version = #version + :one, #updatedAt = :now"
                ),
                "ConditionExpression": "#status = :claimed AND #vol = :sub",
                "ExpressionAttributeNames": {
                    "#status": "status",
                    "#cancelReason": "cancelReason",
                    "#version": "version",
                    "#updatedAt": "updatedAt",
                    "#vol": "volunteerSub",
                },
                "ExpressionAttributeValues": serialize_item(
                    {
                        ":cancelled": "CANCELLED",
                        ":reason": reason,
                        ":claimed": "CLAIMED",
                        ":sub": actor.sub,
                        ":one": 1,
                        ":now": now,
                    }
                ),
            }
        },
        {
            "Update": {
                "TableName": table,
                "Key": serialize_item({"PK": pk, "SK": f"STOCK#{center_id}#{item}"}),
                "UpdateExpression": "SET #reserved = #reserved - :q, #available = #available + :q",
                "ConditionExpression": "#reserved >= :q",
                "ExpressionAttributeNames": {"#reserved": "reserved", "#available": "available"},
                "ExpressionAttributeValues": serialize_item({":q": qty}),
            }
        },
        {
            "Update": {
                "TableName": table,
                "Key": serialize_item({"PK": pk, "SK": f"REQ#{shelter_id}#{item}"}),
                "UpdateExpression": (
                    "SET #committed = #committed - :q, #outstanding = #outstanding + :q, #version = #version + :one"
                ),
                "ConditionExpression": "#committed >= :q",
                "ExpressionAttributeNames": {
                    "#committed": "committed",
                    "#outstanding": "outstanding",
                    "#version": "version",
                },
                "ExpressionAttributeValues": serialize_item({":q": qty, ":one": 1}),
            }
        },
        build_event_put(
            "DeliveryCancelled",
            actor.sub,
            delivery_id,
            {"deliveryId": delivery_id, "centerId": center_id, "shelterId": shelter_id, "item": item, "qty": qty, "reason": reason},
            created_at=now,
        ),
    ]
    _run_transaction(ddb, tx, conflict_code="STATE_CONFLICT")
    updated = get_item(ddb, f"DELIVERY#{delivery_id}", consistent=True)
    assert updated is not None
    return updated


def redirect_delivery(
    ddb: Any, actor: Actor, delivery_id: str, to_shelter_id: str
) -> dict[str, Any]:
    """Redirect a PICKED_UP delivery to another shelter with sufficient outstanding demand."""
    delivery = get_item(ddb, f"DELIVERY#{delivery_id}", consistent=True)
    if not delivery:
        raise ApiError(404, "NOT_FOUND", f"Delivery {delivery_id} not found.")
    if delivery.get("status") != "PICKED_UP":
        raise ApiError(409, "STATE_CONFLICT", "Only PICKED_UP deliveries can be redirected.")

    from_shelter_id = str(delivery["shelterId"])
    if to_shelter_id == from_shelter_id:
        raise ApiError(400, "VALIDATION", "Target shelter must differ from current shelter.")

    target_shelter = get_item(ddb, f"SHELTER#{to_shelter_id}", consistent=True)
    if not target_shelter:
        raise ApiError(404, "NOT_FOUND", f"Target shelter {to_shelter_id} not found.")

    item = str(delivery["item"])
    qty = int(delivery["qty"])
    target_req = get_item(ddb, f"REQ#{to_shelter_id}#{item}", consistent=True)
    if not target_req:
        raise ApiError(404, "NOT_FOUND", f"Target shelter {to_shelter_id} has no {item} request.")
    if int(target_req.get("outstanding", 0)) < qty:
        raise ApiError(409, "DEMAND_CONFLICT", "Target shelter outstanding demand is less than delivery quantity.")

    now = utc_now_iso()
    table = get_table_name()
    pk = get_workspace_pk()

    tx = [
        {
            "Update": {
                "TableName": table,
                "Key": serialize_item({"PK": pk, "SK": f"REQ#{from_shelter_id}#{item}"}),
                "UpdateExpression": (
                    "SET #committed = #committed - :q, #outstanding = #outstanding + :q, #version = #version + :one"
                ),
                "ConditionExpression": "#committed >= :q",
                "ExpressionAttributeNames": {
                    "#committed": "committed",
                    "#outstanding": "outstanding",
                    "#version": "version",
                },
                "ExpressionAttributeValues": serialize_item({":q": qty, ":one": 1}),
            }
        },
        {
            "Update": {
                "TableName": table,
                "Key": serialize_item({"PK": pk, "SK": f"REQ#{to_shelter_id}#{item}"}),
                "UpdateExpression": (
                    "SET #committed = #committed + :q, #outstanding = #outstanding - :q, #version = #version + :one"
                ),
                "ConditionExpression": "#outstanding >= :q",
                "ExpressionAttributeNames": {
                    "#committed": "committed",
                    "#outstanding": "outstanding",
                    "#version": "version",
                },
                "ExpressionAttributeValues": serialize_item({":q": qty, ":one": 1}),
            }
        },
        {
            "Update": {
                "TableName": table,
                "Key": serialize_item({"PK": pk, "SK": f"DELIVERY#{delivery_id}"}),
                "UpdateExpression": (
                    "SET #shelterId = :to, #redirectedFrom = :from, "
                    "#version = #version + :one, #updatedAt = :now"
                ),
                "ConditionExpression": "#status = :picked AND #shelterId = :from",
                "ExpressionAttributeNames": {
                    "#shelterId": "shelterId",
                    "#redirectedFrom": "redirectedFrom",
                    "#version": "version",
                    "#updatedAt": "updatedAt",
                    "#status": "status",
                },
                "ExpressionAttributeValues": serialize_item(
                    {
                        ":to": to_shelter_id,
                        ":from": from_shelter_id,
                        ":picked": "PICKED_UP",
                        ":one": 1,
                        ":now": now,
                    }
                ),
            }
        },
        build_event_put(
            "DeliveryRedirected",
            actor.sub,
            delivery_id,
            {
                "deliveryId": delivery_id,
                "fromShelterId": from_shelter_id,
                "toShelterId": to_shelter_id,
                "item": item,
                "qty": qty,
            },
            created_at=now,
        ),
    ]
    _run_transaction(ddb, tx, conflict_code="DEMAND_CONFLICT")
    updated = get_item(ddb, f"DELIVERY#{delivery_id}", consistent=True)
    assert updated is not None
    return updated
