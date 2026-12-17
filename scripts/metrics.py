"""Compare WinterBridge urgency-first planner against FCFS baseline on a live snapshot."""

from __future__ import annotations

import json
import os
import sys
import urllib.request
from pathlib import Path

import boto3

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.planner import compute_fcfs_baseline, compute_plan


def _api_get(url: str, token: str) -> dict:
    req = urllib.request.Request(url, method="GET")
    req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))["data"]


def _get_token(region: str, pool_id: str, client_id: str, email: str, pw: str) -> str:
    client = boto3.client("cognito-idp", region_name=region)
    resp = client.admin_initiate_auth(
        UserPoolId=pool_id,
        ClientId=client_id,
        AuthFlow="ADMIN_USER_PASSWORD_AUTH",
        AuthParameters={"USERNAME": email, "PASSWORD": pw},
    )
    return resp["AuthenticationResult"]["AccessToken"]


def main() -> int:
    api_url = os.environ["API_URL"].rstrip("/")
    region = os.environ.get("AWS_REGION", "ap-south-1")
    pool_id = os.environ["USER_POOL_ID"]
    client_id = os.environ["TEST_CLIENT_ID"]
    token = _get_token(
        region, pool_id, client_id, os.environ.get("COORD_EMAIL", "coord@example.com"), os.environ["COORD_PW"]
    )

    centers = _api_get(f"{api_url}/centers", token)
    shelters = _api_get(f"{api_url}/shelters", token)
    stocks = [st for c in centers for st in c.get("stock", [])]
    requests = [rq for s in shelters for rq in s.get("requests", [])]

    urgency_plan = compute_plan(centers, stocks, shelters, requests, based_on_event_count=0)
    urgent_fulfilled = sum(int(r["qty"]) for r in urgency_plan["rows"] if int(r["priority"]) == 3)
    fcfs = compute_fcfs_baseline(centers, stocks, shelters, requests)

    comparison = {
        "note": "Straight-line Haversine proxy (6371 km) on current snapshot; not road distance.",
        "urgencyFirst": {
            "fulfilledUnits": urgency_plan["metrics"]["plannedUnits"],
            "urgentUnitsFulfilled": urgent_fulfilled,
            "unmetUnits": urgency_plan["metrics"]["unmetUnits"],
            "unitDistanceKm": float(urgency_plan["metrics"]["unitDistanceKm"]),
        },
        "fcfsBaseline": fcfs,
    }
    print(json.dumps(comparison, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
