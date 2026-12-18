"""API Gateway HTTP API v2 Lambda handler."""

from __future__ import annotations

import json
import os
import re
import time
import urllib.request
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from app.auth import AuthError, extract_actor, require_role
from app.metrics import emit_emf, log_structured
from app.mutations import (
    add_stock,
    cancel_delivery,
    claim_delivery,
    complete_delivery,
    create_center,
    create_shelter,
    pickup_delivery,
    redirect_delivery,
    upsert_request,
)
from app.planner import recompute_and_store_plan
from app.store import (
    count_events,
    get_ddb_client,
    get_item,
    get_table_name,
    get_workspace_pk,
    query_events_page,
    query_prefix,
    serialize_item,
    to_json_safe,
)
from app.validate import (
    ApiError,
    validate_coordinates,
    validate_int,
    validate_item,
    validate_name,
    validate_priority,
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _response(status_code: int, body: dict[str, Any]) -> dict[str, Any]:
    return {
        "statusCode": status_code,
        "headers": {
            "Content-Type": "application/json",
            "Cache-Control": "no-store",
        },
        "body": json.dumps(to_json_safe(body), separators=(",", ":")),
    }


def _error_response(
    status_code: int, code: str, message: str, request_id: str, details: Any = None
) -> dict[str, Any]:
    err: dict[str, Any] = {"code": code, "message": message, "requestId": request_id}
    if details is not None:
        err["details"] = details
    return _response(status_code, {"error": err})


def _get_request_id(event: dict[str, Any], context: Any) -> str:
    rc = event.get("requestContext") or {}
    if rc.get("requestId"):
        return str(rc["requestId"])
    if context is not None and getattr(context, "aws_request_id", None):
        return str(context.aws_request_id)
    return "local"


def _get_method_and_path(event: dict[str, Any]) -> tuple[str, str]:
    rc = event.get("requestContext") or {}
    http_info = rc.get("http") or {}
    method = str(http_info.get("method") or event.get("httpMethod") or "GET").upper()
    path = str(http_info.get("path") or event.get("rawPath") or "/")
    return method, path


def _parse_json_body(event: dict[str, Any]) -> dict[str, Any]:
    raw = event.get("body")
    if raw is None or raw == "":
        return {}
    if event.get("isBase64Encoded"):
        import base64

        raw = base64.b64decode(raw).decode("utf-8")
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ApiError(400, "VALIDATION", "Request body must be valid JSON.") from exc
    if not isinstance(parsed, dict):
        raise ApiError(400, "VALIDATION", "Request body must be a JSON object.")
    return parsed


def _get_header(event: dict[str, Any], name: str) -> str | None:
    headers = event.get("headers") or {}
    target = name.lower()
    for k, v in headers.items():
        if k.lower() == target and v is not None:
            return str(v).strip()
    return None


def _fetch_open_meteo_low(lat: Any, lon: Any) -> tuple[Decimal, str]:
    url = (
        f"https://api.open-meteo.com/v1/forecast?latitude={float(lat)}&longitude={float(lon)}"
        "&daily=temperature_2m_min&forecast_days=1&timezone=UTC"
    )
    req = urllib.request.Request(url, method="GET")
    with urllib.request.urlopen(req, timeout=5) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    daily = payload.get("daily") or {}
    temps = daily.get("temperature_2m_min") or []
    dates = daily.get("time") or []
    if not temps or not dates:
        raise ApiError(502, "WEATHER_UNAVAILABLE", "Open-Meteo returned no daily forecast.")
    return Decimal(str(round(float(temps[0]), 1))), str(dates[0])


def _suggested_priority_from_temp(low_c: Decimal) -> int:
    if low_c <= Decimal("10"):
        return 3
    if low_c <= Decimal("15"):
        return 2
    return 1


def _build_overview(ddb: Any, actor_sub: str, actor_role: str) -> dict[str, Any]:
    centers = {c["id"]: c for c in query_prefix(ddb, "CENTER#", consistent=True)}
    stocks = query_prefix(ddb, "STOCK#", consistent=True)
    shelters = {s["id"]: s for s in query_prefix(ddb, "SHELTER#", consistent=True)}
    requests = query_prefix(ddb, "REQ#", consistent=True)
    plan = get_item(ddb, "PLAN#CURRENT", consistent=True)
    current_events = count_events(ddb, consistent=True)

    if plan is None:
        plan_status = "EMPTY"
    elif int(plan.get("basedOnEventCount", 0)) < current_events:
        plan_status = "UPDATING"
    else:
        plan_status = "READY"

    available = sum(int(s.get("available", 0)) for s in stocks)
    committed = sum(int(s.get("reserved", 0)) + int(s.get("inTransit", 0)) for s in stocks)
    delivered = sum(int(s.get("delivered", 0)) for s in stocks)
    unassigned = sum(int(r.get("outstanding", 0)) for r in requests)
    total_requested = sum(int(r.get("requested", 0)) for r in requests)
    fulfillment_pct = (
        round((delivered / total_requested) * 100.0, 1) if total_requested > 0 else None
    )

    ledger = [
        {
            "centerId": st["centerId"],
            "centerName": centers.get(st["centerId"], {}).get("name", st["centerId"]),
            "item": st["item"],
            "received": int(st.get("received", 0)),
            "available": int(st.get("available", 0)),
            "reserved": int(st.get("reserved", 0)),
            "inTransit": int(st.get("inTransit", 0)),
            "delivered": int(st.get("delivered", 0)),
            "invariantOk": (
                int(st.get("received", 0))
                == int(st.get("available", 0))
                + int(st.get("reserved", 0))
                + int(st.get("inTransit", 0))
                + int(st.get("delivered", 0))
            ),
        }
        for st in sorted(stocks, key=lambda x: (x["centerId"], x["item"]))
    ]

    urgent_requests = [
        {
            "shelterId": r["shelterId"],
            "shelterName": shelters.get(r["shelterId"], {}).get("name", r["shelterId"]),
            "item": r["item"],
            "requested": int(r["requested"]),
            "committed": int(r["committed"]),
            "delivered": int(r["delivered"]),
            "outstanding": int(r["outstanding"]),
            "priority": int(r["priority"]),
        }
        for r in sorted(
            requests,
            key=lambda x: (-int(x["priority"]), str(x["createdAt"]), x["shelterId"], x["item"]),
        )
        if int(r.get("outstanding", 0)) > 0
    ]

    return {
        "workspaceId": os.environ.get("WORKSPACE_ID", "demo"),
        "actor": {"sub": actor_sub, "role": actor_role},
        "totals": {
            "available": available,
            "committed": committed,
            "delivered": delivered,
            "unassignedNeed": unassigned,
            "requested": total_requested,
            "fulfillmentPct": fulfillment_pct,
        },
        "ledger": ledger,
        "planStatus": plan_status,
        "urgentRequests": urgent_requests,
    }


def handler(event: dict[str, Any], context: Any = None, ddb: Any = None) -> dict[str, Any]:
    """Main HTTP API entrypoint."""
    request_id = _get_request_id(event, context)
    method, path = _get_method_and_path(event)

    try:
        if method == "GET" and path == "/health":
            return _response(
                200,
                {
                    "data": {
                        "status": "ok",
                        "service": "winterbridge-api",
                        "time": _utc_now_iso(),
                    }
                },
            )

        actor = extract_actor(event)
        client = ddb or get_ddb_client()

        if method == "GET" and path == "/overview":
            require_role(actor, ("coordinator", "volunteer", "viewer"))
            return _response(200, {"data": _build_overview(client, actor.sub, actor.role)})

        if method == "GET" and path == "/centers":
            require_role(actor, ("coordinator", "volunteer", "viewer"))
            centers = query_prefix(client, "CENTER#", consistent=True)
            stocks = query_prefix(client, "STOCK#", consistent=True)
            by_center: dict[str, list[dict[str, Any]]] = {}
            for st in stocks:
                by_center.setdefault(st["centerId"], []).append(st)
            result = []
            for c in sorted(centers, key=lambda x: x["id"]):
                c_out = dict(c)
                c_out.pop("PK", None)
                c_out.pop("SK", None)
                c_out["stock"] = [
                    {k: v for k, v in s.items() if k not in ("PK", "SK")}
                    for s in sorted(by_center.get(c["id"], []), key=lambda x: x["item"])
                ]
                result.append(c_out)
            return _response(200, {"data": result})

        if method == "POST" and path == "/centers":
            require_role(actor, ("coordinator",))
            body = _parse_json_body(event)
            name = validate_name(body.get("name"))
            lat, lon = validate_coordinates(body.get("lat"), body.get("lon"))
            center = create_center(client, actor, name, lat, lon)
            out = {k: v for k, v in center.items() if k not in ("PK", "SK")}
            return _response(201, {"data": out})

        stock_match = re.fullmatch(r"/centers/([^/]+)/stock", path)
        if method == "POST" and stock_match:
            require_role(actor, ("coordinator",))
            center_id = stock_match.group(1)
            body = _parse_json_body(event)
            item = validate_item(body.get("item"))
            qty = validate_int(body.get("quantity"), "quantity", min_value=1)
            stock = add_stock(client, actor, center_id, item, qty)
            out = {k: v for k, v in stock.items() if k not in ("PK", "SK")}
            return _response(200, {"data": out})

        if method == "GET" and path == "/shelters":
            require_role(actor, ("coordinator", "volunteer", "viewer"))
            shelters = query_prefix(client, "SHELTER#", consistent=True)
            requests = query_prefix(client, "REQ#", consistent=True)
            weathers = {w["SK"].split("#", 1)[1]: w for w in query_prefix(client, "WEATHER#", consistent=True)}
            by_shelter: dict[str, list[dict[str, Any]]] = {}
            for r in requests:
                by_shelter.setdefault(r["shelterId"], []).append(r)
            result = []
            for s in sorted(shelters, key=lambda x: x["id"]):
                s_out = {k: v for k, v in s.items() if k not in ("PK", "SK")}
                s_out["requests"] = [
                    {k: v for k, v in r.items() if k not in ("PK", "SK")}
                    for r in sorted(by_shelter.get(s["id"], []), key=lambda x: x["item"])
                ]
                w = weathers.get(s["id"])
                if w:
                    s_out["weather"] = {k: v for k, v in w.items() if k not in ("PK", "SK")}
                result.append(s_out)
            return _response(200, {"data": result})

        if method == "POST" and path == "/shelters":
            require_role(actor, ("coordinator",))
            body = _parse_json_body(event)
            name = validate_name(body.get("name"))
            lat, lon = validate_coordinates(body.get("lat"), body.get("lon"))
            shelter = create_shelter(client, actor, name, lat, lon)
            out = {k: v for k, v in shelter.items() if k not in ("PK", "SK")}
            return _response(201, {"data": out})

        req_match = re.fullmatch(r"/shelters/([^/]+)/requests/([^/]+)", path)
        if method == "PUT" and req_match:
            require_role(actor, ("coordinator",))
            shelter_id = req_match.group(1)
            item = validate_item(req_match.group(2))
            body = _parse_json_body(event)
            requested = validate_int(body.get("requested"), "requested", min_value=0)
            priority = validate_priority(body.get("priority"))
            expected_version = validate_int(body.get("expectedVersion"), "expectedVersion", min_value=0)
            req_item = upsert_request(
                client, actor, shelter_id, item, requested, priority, expected_version
            )
            out = {k: v for k, v in req_item.items() if k not in ("PK", "SK")}
            return _response(200, {"data": out})

        if method == "GET" and path == "/plan":
            require_role(actor, ("coordinator", "volunteer", "viewer"))
            plan = get_item(client, "PLAN#CURRENT", consistent=True)
            current_events = count_events(client, consistent=True)
            if plan is None:
                return _response(
                    200,
                    {
                        "data": {
                            "planId": None,
                            "status": "EMPTY",
                            "basedOnEventCount": 0,
                            "currentEventCount": current_events,
                            "generatedAt": None,
                            "algorithm": "urgency-first-nearest-haversine",
                            "rows": [],
                            "unmet": [],
                            "metrics": {"plannedUnits": 0, "unmetUnits": 0, "unitDistanceKm": 0},
                        }
                    },
                )
            based_on = int(plan.get("basedOnEventCount", 0))
            status = "READY" if based_on >= current_events else "UPDATING"
            return _response(
                200,
                {
                    "data": {
                        "planId": plan.get("planId"),
                        "status": status,
                        "basedOnEventCount": based_on,
                        "currentEventCount": current_events,
                        "generatedAt": plan.get("generatedAt"),
                        "algorithm": plan.get("algorithm"),
                        "rows": plan.get("rows", []),
                        "unmet": plan.get("unmet", []),
                        "metrics": plan.get("metrics", {}),
                    }
                },
            )

        if method == "POST" and path == "/plan/refresh":
            require_role(actor, ("coordinator",))
            plan_item, _ = recompute_and_store_plan(client)
            based_on = int(plan_item["basedOnEventCount"])
            return _response(
                200,
                {
                    "data": {
                        "planId": plan_item["planId"],
                        "status": "READY",
                        "basedOnEventCount": based_on,
                        "currentEventCount": based_on,
                        "generatedAt": plan_item["generatedAt"],
                        "algorithm": plan_item["algorithm"],
                        "rows": plan_item["rows"],
                        "unmet": plan_item["unmet"],
                        "metrics": plan_item["metrics"],
                    }
                },
            )

        if method == "GET" and path == "/deliveries":
            require_role(actor, ("coordinator", "volunteer", "viewer"))
            deliveries = query_prefix(client, "DELIVERY#", consistent=True)
            if actor.role == "volunteer":
                deliveries = [d for d in deliveries if d.get("volunteerSub") == actor.sub]
            cleaned = [
                {k: v for k, v in d.items() if k not in ("PK", "SK")}
                for d in sorted(deliveries, key=lambda x: str(x.get("createdAt", "")), reverse=True)
            ]
            return _response(200, {"data": cleaned})

        if method == "POST" and path == "/deliveries/claim":
            require_role(actor, ("volunteer",))
            idem_key = _get_header(event, "Idempotency-Key")
            if not idem_key or len(idem_key) > 128:
                raise ApiError(400, "VALIDATION", "Idempotency-Key header is required.")
            body = _parse_json_body(event)
            row_id = body.get("rowId")
            if not isinstance(row_id, str) or not row_id.strip():
                raise ApiError(400, "VALIDATION", "rowId is required.")
            qty = validate_int(body.get("qty"), "qty", min_value=1)
            t0 = time.perf_counter()
            try:
                status, delivery_data, retries = claim_delivery(
                    client, actor, idem_key, row_id.strip(), qty
                )
                metrics_list: list[tuple[str, float | int, str]] = [("ClaimSuccess", 1, "Count")]
                if retries > 0:
                    metrics_list.append(("TransactionRetry", retries, "Count"))
                emit_emf("api", metrics_list, fields={"requestId": request_id})
                log_structured(request_id, "Claim", f"HTTP_{status}", (time.perf_counter() - t0) * 1000.0)
                return _response(status, {"data": delivery_data})
            except ApiError as exc:
                if exc.status_code == 409:
                    emit_emf("api", [("ClaimConflict", 1, "Count")], fields={"requestId": request_id, "code": exc.code})
                log_structured(request_id, "Claim", exc.code, (time.perf_counter() - t0) * 1000.0)
                raise

        if method == "POST" and path == "/weather/refresh":
            require_role(actor, ("coordinator",))
            shelters = query_prefix(client, "SHELTER#", consistent=True)
            now_iso = _utc_now_iso()
            results = []
            for s in sorted(shelters, key=lambda x: x["id"]):
                low_c, forecast_date = _fetch_open_meteo_low(s["lat"], s["lon"])
                weather_item = {
                    "PK": get_workspace_pk(),
                    "SK": f"WEATHER#{s['id']}",
                    "shelterId": s["id"],
                    "lowC": low_c,
                    "forecastDate": forecast_date,
                    "fetchedAt": now_iso,
                    "source": "Open-Meteo",
                    "suggestedPriority": _suggested_priority_from_temp(low_c),
                }
                client.put_item(TableName=get_table_name(), Item=serialize_item(weather_item))
                results.append({k: v for k, v in weather_item.items() if k not in ("PK", "SK")})
            return _response(200, {"data": results})

        pickup_match = re.fullmatch(r"/deliveries/([^/]+)/pickup", path)
        if method == "POST" and pickup_match:
            require_role(actor, ("volunteer",))
            updated = pickup_delivery(client, actor, pickup_match.group(1))
            out = {k: v for k, v in updated.items() if k not in ("PK", "SK")}
            return _response(200, {"data": out})

        complete_match = re.fullmatch(r"/deliveries/([^/]+)/complete", path)
        if method == "POST" and complete_match:
            require_role(actor, ("volunteer",))
            updated = complete_delivery(client, actor, complete_match.group(1))
            out = {k: v for k, v in updated.items() if k not in ("PK", "SK")}
            return _response(200, {"data": out})

        cancel_match = re.fullmatch(r"/deliveries/([^/]+)/cancel", path)
        if method == "POST" and cancel_match:
            require_role(actor, ("volunteer",))
            body = _parse_json_body(event)
            raw_reason = body.get("reason")
            reason = "VOLUNTEER_CANCELLED"
            if raw_reason is not None:
                reason = validate_name(raw_reason, field="reason")
            updated = cancel_delivery(client, actor, cancel_match.group(1), reason=reason)
            out = {k: v for k, v in updated.items() if k not in ("PK", "SK")}
            return _response(200, {"data": out})

        redirect_match = re.fullmatch(r"/deliveries/([^/]+)/redirect", path)
        if method == "POST" and redirect_match:
            require_role(actor, ("coordinator",))
            body = _parse_json_body(event)
            to_shelter_id = validate_name(body.get("toShelterId"), field="toShelterId")
            updated = redirect_delivery(client, actor, redirect_match.group(1), to_shelter_id)
            out = {k: v for k, v in updated.items() if k not in ("PK", "SK")}
            return _response(200, {"data": out})

        if method == "GET" and path == "/events":
            require_role(actor, ("coordinator", "viewer"))
            params = event.get("queryStringParameters") or {}
            raw_limit = params.get("limit", "30")
            try:
                limit = int(raw_limit)
            except (TypeError, ValueError):
                raise ApiError(400, "VALIDATION", "limit must be an integer.")
            if not (1 <= limit <= 100):
                raise ApiError(400, "VALIDATION", "limit must be between 1 and 100.")
            cursor = params.get("cursor") or None
            event_type = params.get("type") or None
            items, next_cursor = query_events_page(
                client, limit=limit, cursor=cursor, event_type=event_type
            )
            cleaned = [{k: v for k, v in it.items() if k not in ("PK", "SK")} for it in items]
            return _response(200, {"data": {"items": cleaned, "nextCursor": next_cursor}})

        return _error_response(404, "NOT_FOUND", f"Route not found: {method} {path}", request_id)
    except AuthError as exc:
        return _error_response(exc.status_code, exc.code, exc.message, request_id)
    except ApiError as exc:
        return _error_response(exc.status_code, exc.code, exc.message, request_id, exc.details)
    except Exception:
        return _error_response(500, "INTERNAL_ERROR", "An unexpected error occurred.", request_id)
