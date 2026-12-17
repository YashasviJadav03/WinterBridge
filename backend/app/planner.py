"""Deterministic, explainable urgency-first nearest allocation planner."""

from __future__ import annotations

import math
import time
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from botocore.exceptions import ClientError

from app.store import (
    count_events,
    get_table_name,
    get_workspace_pk,
    query_prefix,
    serialize_item,
)

EARTH_RADIUS_KM = 6371.0
PRIORITY_LABELS = {3: "Urgent (3/3)", 2: "High (2/3)", 1: "Standard (1/3)"}


def haversine_km(lat1: Any, lon1: Any, lat2: Any, lon2: Any) -> float:
    """Raw straight-line Haversine distance in km (radius 6371 km)."""
    phi1 = math.radians(float(lat1))
    phi2 = math.radians(float(lat2))
    d_phi = math.radians(float(lat2) - float(lat1))
    d_lam = math.radians(float(lon2) - float(lon1))
    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lam / 2.0) ** 2
    )
    return 2.0 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def _format_reason(
    priority: int,
    qty: int,
    orig_outstanding: int,
    remaining_after: int,
    is_first_candidate: bool,
) -> str:
    prio_label = PRIORITY_LABELS.get(priority, f"Priority ({priority}/3)")
    if qty == orig_outstanding:
        prefix = "nearest eligible centre" if is_first_candidate else "eligible centre"
        return f"{prio_label}, {prefix}, {qty} of {orig_outstanding} requested units"
    if remaining_after > 0:
        return (
            f"{prio_label}, {qty} of {orig_outstanding} requested units "
            f"(stock limited, {remaining_after} unmet)"
        )
    return f"{prio_label}, {qty} of {orig_outstanding} requested units (split allocation)"


def compute_plan(
    centers: list[dict[str, Any]],
    stock_items: list[dict[str, Any]],
    shelters: list[dict[str, Any]],
    requests: list[dict[str, Any]],
    based_on_event_count: int = 0,
) -> dict[str, Any]:
    """Compute the deterministic urgency-first nearest-centre allocation plan."""
    active_centers = {c["id"]: c for c in centers if c.get("active", True)}
    active_shelters = {s["id"]: s for s in shelters if s.get("active", True)}

    available: dict[tuple[str, str], int] = {}
    for st in stock_items:
        cid = st["centerId"]
        item = st["item"]
        if cid in active_centers:
            qty = int(st.get("available", 0))
            if qty > 0:
                available[(cid, item)] = qty

    active_requests = [
        r
        for r in requests
        if r.get("shelterId") in active_shelters and int(r.get("outstanding", 0)) > 0
    ]
    sorted_requests = sorted(
        active_requests,
        key=lambda r: (
            -int(r["priority"]),
            str(r["createdAt"]),
            str(r["shelterId"]),
            str(r["item"]),
        ),
    )

    rows: list[dict[str, Any]] = []
    unmet: list[dict[str, Any]] = []

    for req in sorted_requests:
        sid = req["shelterId"]
        item = req["item"]
        prio = int(req["priority"])
        orig_outstanding = int(req["outstanding"])
        remaining = orig_outstanding
        shelter = active_shelters[sid]

        candidates = [
            (
                haversine_km(
                    active_centers[cid]["lat"],
                    active_centers[cid]["lon"],
                    shelter["lat"],
                    shelter["lon"],
                ),
                cid,
            )
            for (cid, st_item), avail in available.items()
            if st_item == item and avail > 0
        ]
        candidates.sort(key=lambda pair: (pair[0], pair[1]))

        for idx, (raw_dist, cid) in enumerate(candidates):
            if len(rows) >= 100:
                break
            key = (cid, item)
            q = min(available[key], remaining)
            if q <= 0:
                continue
            available[key] -= q
            remaining -= q
            dist_dec = Decimal(str(round(raw_dist, 2)))
            rows.append(
                {
                    "rowId": f"{cid}.{sid}.{item}",
                    "centerId": cid,
                    "shelterId": sid,
                    "item": item,
                    "qty": q,
                    "distanceKm": dist_dec,
                    "priority": prio,
                    "reason": _format_reason(prio, q, orig_outstanding, remaining, idx == 0),
                }
            )
            if remaining == 0:
                break

        if remaining > 0:
            unmet.append(
                {
                    "shelterId": sid,
                    "item": item,
                    "qty": remaining,
                    "priority": prio,
                }
            )

    planned_units = sum(int(r["qty"]) for r in rows)
    unmet_units = sum(int(u["qty"]) for u in unmet)
    unit_km = sum(int(r["qty"]) * float(r["distanceKm"]) for r in rows)

    return {
        "planId": f"p{based_on_event_count:06d}",
        "basedOnEventCount": based_on_event_count,
        "algorithm": "urgency-first-nearest-haversine",
        "rows": rows,
        "unmet": unmet,
        "metrics": {
            "plannedUnits": planned_units,
            "unmetUnits": unmet_units,
            "unitDistanceKm": Decimal(str(round(unit_km, 2))),
        },
    }


def compute_fcfs_baseline(
    centers: list[dict[str, Any]],
    stock_items: list[dict[str, Any]],
    shelters: list[dict[str, Any]],
    requests: list[dict[str, Any]],
) -> dict[str, Any]:
    """First-come-first-served baseline (oldest createdAt first, priority ignored)."""
    active_centers = {c["id"]: c for c in centers if c.get("active", True)}
    active_shelters = {s["id"]: s for s in shelters if s.get("active", True)}

    available: dict[tuple[str, str], int] = {
        (st["centerId"], st["item"]): int(st.get("available", 0))
        for st in stock_items
        if st.get("centerId") in active_centers and int(st.get("available", 0)) > 0
    }
    active_requests = sorted(
        [
            r
            for r in requests
            if r.get("shelterId") in active_shelters and int(r.get("outstanding", 0)) > 0
        ],
        key=lambda r: (str(r["createdAt"]), str(r["shelterId"]), str(r["item"])),
    )

    fulfilled_units = 0
    urgent_fulfilled = 0
    unmet_units = 0
    unit_distance = 0.0

    for req in active_requests:
        sid = req["shelterId"]
        item = req["item"]
        prio = int(req["priority"])
        remaining = int(req["outstanding"])
        shelter = active_shelters[sid]

        candidates = sorted(
            [
                (
                    haversine_km(
                        active_centers[cid]["lat"],
                        active_centers[cid]["lon"],
                        shelter["lat"],
                        shelter["lon"],
                    ),
                    cid,
                )
                for (cid, st_item), avail in available.items()
                if st_item == item and avail > 0
            ],
            key=lambda pair: (pair[0], pair[1]),
        )
        for raw_dist, cid in candidates:
            q = min(available[(cid, item)], remaining)
            if q <= 0:
                continue
            available[(cid, item)] -= q
            remaining -= q
            fulfilled_units += q
            if prio == 3:
                urgent_fulfilled += q
            unit_distance += q * round(raw_dist, 2)
            if remaining == 0:
                break
        unmet_units += remaining

    return {
        "fulfilledUnits": fulfilled_units,
        "urgentUnitsFulfilled": urgent_fulfilled,
        "unmetUnits": unmet_units,
        "unitDistanceKm": round(unit_distance, 2),
    }


def recompute_and_store_plan(
    ddb: Any,
    newest_event_created_at: str | None = None,
) -> tuple[dict[str, Any], dict[str, float]]:
    """Read consistent snapshot (bracketed event count) and conditionally put PLAN#CURRENT."""
    t0 = time.perf_counter()
    c1 = 0
    centers: list[dict[str, Any]] = []
    stocks: list[dict[str, Any]] = []
    shelters: list[dict[str, Any]] = []
    requests: list[dict[str, Any]] = []

    for _ in range(3):
        c1 = count_events(ddb, consistent=True)
        centers = query_prefix(ddb, "CENTER#", consistent=True)
        stocks = query_prefix(ddb, "STOCK#", consistent=True)
        shelters = query_prefix(ddb, "SHELTER#", consistent=True)
        requests = query_prefix(ddb, "REQ#", consistent=True)
        c2 = count_events(ddb, consistent=True)
        if c1 == c2:
            break
    else:
        raise RuntimeError("Snapshot event count changed during bracketed read.")

    plan = compute_plan(centers, stocks, shelters, requests, based_on_event_count=c1)
    now_dt = datetime.now(timezone.utc)
    now_iso = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    plan_item = {
        "PK": get_workspace_pk(),
        "SK": "PLAN#CURRENT",
        "planId": plan["planId"],
        "basedOnEventCount": c1,
        "generatedAt": now_iso,
        "algorithm": plan["algorithm"],
        "rows": plan["rows"],
        "unmet": plan["unmet"],
        "metrics": plan["metrics"],
    }

    try:
        ddb.put_item(
            TableName=get_table_name(),
            Item=serialize_item(plan_item),
            ConditionExpression="attribute_not_exists(#pk) OR #basedOn < :c1",
            ExpressionAttributeNames={"#pk": "PK", "#basedOn": "basedOnEventCount"},
            ExpressionAttributeValues=serialize_item({":c1": c1}),
        )
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
            raise

    duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    lag_ms = 0.0
    if newest_event_created_at:
        try:
            ev_dt = datetime.fromisoformat(newest_event_created_at.replace("Z", "+00:00"))
            lag_ms = max(0.0, round((now_dt - ev_dt).total_seconds() * 1000.0, 2))
        except ValueError:
            lag_ms = 0.0

    return plan_item, {"durationMs": duration_ms, "lagMs": lag_ms}
