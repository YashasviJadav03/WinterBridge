"""DynamoDB Streams planner Lambda handler."""

from __future__ import annotations

from typing import Any

from app.metrics import emit_emf
from app.planner import recompute_and_store_plan
from app.store import get_ddb_client


def _is_event_insert(record: dict[str, Any]) -> bool:
    if record.get("eventName") != "INSERT":
        return False
    ddb_data = record.get("dynamodb") or {}
    keys = ddb_data.get("Keys") or {}
    sk = (keys.get("SK") or {}).get("S", "")
    return sk.startswith("EVENT#")


def handler(event: dict[str, Any], context: Any = None, ddb: Any = None) -> dict[str, Any]:
    """Process filtered DynamoDB stream batches with partial batch failure reporting."""
    _ = context
    records = event.get("Records") or []
    event_records = [r for r in records if _is_event_insert(r)]
    if not event_records:
        return {"batchItemFailures": []}

    newest_created_at: str | None = None
    for rec in event_records:
        new_img = (rec.get("dynamodb") or {}).get("NewImage") or {}
        created_at = (new_img.get("createdAt") or {}).get("S")
        if created_at and (newest_created_at is None or created_at > newest_created_at):
            newest_created_at = created_at

    client = ddb or get_ddb_client()
    try:
        plan_item, timings = recompute_and_store_plan(
            client, newest_event_created_at=newest_created_at
        )
        emit_emf(
            "planner",
            [
                ("PlanLagMs", timings["lagMs"], "Milliseconds"),
                ("PlanDurationMs", timings["durationMs"], "Milliseconds"),
            ],
            fields={"planId": plan_item["planId"]},
        )
        return {"batchItemFailures": []}
    except Exception:
        first_seq = None
        for rec in event_records:
            seq = (rec.get("dynamodb") or {}).get("SequenceNumber")
            if seq:
                first_seq = seq
                break
        if first_seq:
            return {"batchItemFailures": [{"itemIdentifier": first_seq}]}
        return {"batchItemFailures": []}
