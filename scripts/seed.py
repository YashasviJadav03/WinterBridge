"""Seed the synthetic demo fixture through the real WinterBridge API as coordinator.

Refuses to run on a non-empty workspace or a fixture exceeding demo caps.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

import boto3


def _api_request(
    method: str, url: str, token: str, payload: dict | None = None
) -> tuple[int, dict]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", f"Bearer {token}")
    if payload is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8") or "{}"
        raise RuntimeError(f"{method} {url} failed ({err.code}): {raw}") from err


def _get_coordinator_token(region: str, pool_id: str, client_id: str, email: str, password: str) -> str:
    client = boto3.client("cognito-idp", region_name=region)
    resp = client.admin_initiate_auth(
        UserPoolId=pool_id,
        ClientId=client_id,
        AuthFlow="ADMIN_USER_PASSWORD_AUTH",
        AuthParameters={"USERNAME": email, "PASSWORD": password},
    )
    return resp["AuthenticationResult"]["AccessToken"]


def main() -> int:
    fixture_path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("fixtures/demo.json")
    fixture = json.loads(fixture_path.read_text(encoding="utf-8"))

    centers = fixture.get("centers", [])
    shelters = fixture.get("shelters", [])
    if len(centers) > 20 or len(shelters) > 20:
        raise ValueError("Fixture exceeds demo cap (max 20 centres, 20 shelters).")

    api_url = os.environ["API_URL"].rstrip("/")
    region = os.environ.get("AWS_REGION", "ap-south-1")
    pool_id = os.environ["USER_POOL_ID"]
    test_client_id = os.environ["TEST_CLIENT_ID"]
    coord_email = os.environ.get("COORD_EMAIL", "coord@example.com")
    coord_pw = os.environ["COORD_PW"]

    token = _get_coordinator_token(region, pool_id, test_client_id, coord_email, coord_pw)

    _, existing_centers = _api_request("GET", f"{api_url}/centers", token)
    _, existing_shelters = _api_request("GET", f"{api_url}/shelters", token)
    if existing_centers["data"] or existing_shelters["data"]:
        print("Workspace is not empty; refusing to seed.", file=sys.stderr)
        return 1

    for c in centers:
        _, created = _api_request(
            "POST",
            f"{api_url}/centers",
            token,
            {"name": c["name"], "lat": c["lat"], "lon": c["lon"]},
        )
        cid = created["data"]["id"]
        for st in c.get("stock", []):
            _api_request(
                "POST",
                f"{api_url}/centers/{cid}/stock",
                token,
                {"item": st["item"], "quantity": st["quantity"]},
            )
        print(f"Seeded centre {cid}: {c['name']}")

    for s in shelters:
        _, created = _api_request(
            "POST",
            f"{api_url}/shelters",
            token,
            {"name": s["name"], "lat": s["lat"], "lon": s["lon"]},
        )
        sid = created["data"]["id"]
        for rq in s.get("requests", []):
            _api_request(
                "PUT",
                f"{api_url}/shelters/{sid}/requests/{rq['item']}",
                token,
                {
                    "requested": rq["requested"],
                    "priority": rq["priority"],
                    "expectedVersion": 0,
                },
            )
        print(f"Seeded shelter {sid}: {s['name']}")

    print("Synthetic seed completed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
