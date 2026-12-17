"""Low-level DynamoDB store using ExpressionAttributeNames and TypeSerializer."""

from __future__ import annotations

import base64
import json
import os
import secrets
import time
from decimal import Decimal
from typing import Any

import boto3
from boto3.dynamodb.types import TypeDeserializer, TypeSerializer

_SERIALIZER = TypeSerializer()
_DESERIALIZER = TypeDeserializer()
_CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def get_ddb_client():
    """Return a low-level DynamoDB client."""
    return boto3.client("dynamodb")


def get_table_name() -> str:
    return os.environ["TABLE_NAME"]


def get_workspace_pk() -> str:
    ws_id = os.environ.get("WORKSPACE_ID", "demo")
    return f"WS#{ws_id}"


def new_ulid() -> str:
    """Generate a lexicographically sortable 26-char Crockford Base32 ULID."""
    ts_ms = int(time.time() * 1000)
    rand_bits = int.from_bytes(secrets.token_bytes(10), "big")
    val = (ts_ms << 80) | rand_bits
    chars = []
    for _ in range(26):
        chars.append(_CROCKFORD[val & 0x1F])
        val >>= 5
    return "".join(reversed(chars))


def serialize_item(item: dict[str, Any]) -> dict[str, Any]:
    return {k: _SERIALIZER.serialize(v) for k, v in item.items()}


def deserialize_item(raw: dict[str, Any]) -> dict[str, Any]:
    return {k: _DESERIALIZER.deserialize(v) for k, v in raw.items()}


def to_json_safe(value: Any) -> Any:
    """Explicitly convert Decimal and nested structures for JSON responses."""
    if isinstance(value, Decimal):
        if value == value.to_integral_value():
            return int(value)
        return float(value)
    if isinstance(value, list):
        return [to_json_safe(v) for v in value]
    if isinstance(value, dict):
        return {k: to_json_safe(v) for k, v in value.items()}
    return value


def get_item(ddb: Any, sk: str, consistent: bool = True) -> dict[str, Any] | None:
    resp = ddb.get_item(
        TableName=get_table_name(),
        Key=serialize_item({"PK": get_workspace_pk(), "SK": sk}),
        ConsistentRead=consistent,
    )
    raw = resp.get("Item")
    return deserialize_item(raw) if raw else None


def query_prefix(ddb: Any, sk_prefix: str, consistent: bool = True) -> list[dict[str, Any]]:
    """Query all items under the workspace PK whose SK begins with sk_prefix."""
    table = get_table_name()
    pk = get_workspace_pk()
    items: list[dict[str, Any]] = []
    kwargs: dict[str, Any] = {
        "TableName": table,
        "KeyConditionExpression": "#pk = :pk AND begins_with(#sk, :prefix)",
        "ExpressionAttributeNames": {"#pk": "PK", "#sk": "SK"},
        "ExpressionAttributeValues": serialize_item({":pk": pk, ":prefix": sk_prefix}),
        "ConsistentRead": consistent,
    }
    while True:
        resp = ddb.query(**kwargs)
        for raw in resp.get("Items", []):
            items.append(deserialize_item(raw))
        lek = resp.get("LastEvaluatedKey")
        if not lek:
            break
        kwargs["ExclusiveStartKey"] = lek
    return items


def count_events(ddb: Any, consistent: bool = True) -> int:
    """Count immutable EVENT# items with paginated Select=COUNT."""
    table = get_table_name()
    pk = get_workspace_pk()
    total = 0
    kwargs: dict[str, Any] = {
        "TableName": table,
        "KeyConditionExpression": "#pk = :pk AND begins_with(#sk, :prefix)",
        "ExpressionAttributeNames": {"#pk": "PK", "#sk": "SK"},
        "ExpressionAttributeValues": serialize_item({":pk": pk, ":prefix": "EVENT#"}),
        "Select": "COUNT",
        "ConsistentRead": consistent,
    }
    while True:
        resp = ddb.query(**kwargs)
        total += int(resp.get("Count", 0))
        lek = resp.get("LastEvaluatedKey")
        if not lek:
            break
        kwargs["ExclusiveStartKey"] = lek
    return total


def query_events_page(
    ddb: Any,
    limit: int = 30,
    cursor: str | None = None,
    event_type: str | None = None,
) -> tuple[list[dict[str, Any]], str | None]:
    """Query descending audit events with optional cursor and type filter."""
    table = get_table_name()
    pk = get_workspace_pk()
    names: dict[str, str] = {"#pk": "PK", "#sk": "SK"}
    values: dict[str, Any] = {":pk": pk, ":prefix": "EVENT#"}
    kwargs: dict[str, Any] = {
        "TableName": table,
        "KeyConditionExpression": "#pk = :pk AND begins_with(#sk, :prefix)",
        "ScanIndexForward": False,
        "Limit": limit,
    }
    if event_type:
        names["#type"] = "type"
        values[":etype"] = event_type
        kwargs["FilterExpression"] = "#type = :etype"
    kwargs["ExpressionAttributeNames"] = names
    kwargs["ExpressionAttributeValues"] = serialize_item(values)
    if cursor:
        raw_key = json.loads(base64.urlsafe_b64decode(cursor.encode("ascii")).decode("utf-8"))
        kwargs["ExclusiveStartKey"] = serialize_item(raw_key)

    resp = ddb.query(**kwargs)
    items = [deserialize_item(raw) for raw in resp.get("Items", [])]
    lek = resp.get("LastEvaluatedKey")
    next_cursor: str | None = None
    if lek:
        plain_lek = deserialize_item(lek)
        next_cursor = base64.urlsafe_b64encode(
            json.dumps(plain_lek, separators=(",", ":")).encode("utf-8")
        ).decode("ascii")
    return items, next_cursor
