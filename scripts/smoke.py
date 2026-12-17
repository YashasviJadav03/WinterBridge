"""Smoke test against a deployed WinterBridge API stack.

Reads API_URL, USER_POOL_ID, TEST_CLIENT_ID, COORD_EMAIL, COORD_PW,
VOLUNTEER1_EMAIL, VOLUNTEER1_PW from environment variables.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request

import boto3


def _http_get(url: str, token: str | None = None) -> tuple[int, dict]:
    req = urllib.request.Request(url, method="GET")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8") or "{}"
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            parsed = {"raw": raw}
        return err.code, parsed


def _get_access_token(
    region: str, pool_id: str, client_id: str, username: str, password: str
) -> str:
    client = boto3.client("cognito-idp", region_name=region)
    resp = client.admin_initiate_auth(
        UserPoolId=pool_id,
        ClientId=client_id,
        AuthFlow="ADMIN_USER_PASSWORD_AUTH",
        AuthParameters={"USERNAME": username, "PASSWORD": password},
    )
    return resp["AuthenticationResult"]["AccessToken"]


def main() -> int:
    api_url = os.environ["API_URL"].rstrip("/")
    region = os.environ.get("AWS_REGION", "ap-south-1")
    pool_id = os.environ["USER_POOL_ID"]
    test_client_id = os.environ["TEST_CLIENT_ID"]
    coord_email = os.environ.get("COORD_EMAIL", "coord@example.com")
    coord_pw = os.environ["COORD_PW"]
    vol_email = os.environ.get("VOLUNTEER1_EMAIL", "volunteer1@example.com")
    vol_pw = os.environ["VOLUNTEER1_PW"]

    status, body = _http_get(f"{api_url}/health")
    assert status == 200, f"/health expected 200, got {status}: {body}"
    print(f"GET /health -> {status} {body}")

    status, body = _http_get(f"{api_url}/overview")
    assert status == 401, f"Unauthenticated /overview expected 401, got {status}: {body}"
    print(f"GET /overview (no token) -> {status}")

    coord_token = _get_access_token(region, pool_id, test_client_id, coord_email, coord_pw)
    status, body = _http_get(f"{api_url}/overview", token=coord_token)
    assert status == 200, f"Coordinator /overview expected 200, got {status}: {body}"
    print(f"GET /overview (coordinator) -> {status}")

    vol_token = _get_access_token(region, pool_id, test_client_id, vol_email, vol_pw)
    status, body = _http_get(f"{api_url}/overview", token=vol_token)
    assert status == 200, f"Volunteer /overview expected 200, got {status}: {body}"
    print(f"GET /overview (volunteer) -> {status}")

    print("Smoke test passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
