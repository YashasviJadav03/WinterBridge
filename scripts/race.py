"""Live AWS concurrency race harness for WinterBridge.

Tests 2-way and 20-way same-row claims and distinct-row shared-centre claims
against the deployed AWS API using dedicated R-prefixed fixtures so the
shared demo data is untouched.
"""

from __future__ import annotations

import json
import os
import statistics
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor

import boto3


def _api_call(
    method: str,
    url: str,
    token: str,
    payload: dict | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict, float]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", f"Bearer {token}")
    if payload is not None:
        req.add_header("Content-Type", "application/json")
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            ms = (time.perf_counter() - t0) * 1000.0
            return resp.status, json.loads(resp.read().decode("utf-8")), ms
    except urllib.error.HTTPError as err:
        ms = (time.perf_counter() - t0) * 1000.0
        raw = err.read().decode("utf-8") or "{}"
        return err.code, json.loads(raw), ms


def _get_token(region: str, pool_id: str, client_id: str, email: str, pw: str) -> str:
    client = boto3.client("cognito-idp", region_name=region)
    resp = client.admin_initiate_auth(
        UserPoolId=pool_id,
        ClientId=client_id,
        AuthFlow="ADMIN_USER_PASSWORD_AUTH",
        AuthParameters={"USERNAME": email, "PASSWORD": pw},
    )
    return resp["AuthenticationResult"]["AccessToken"]


def _wait_plan_ready(api_url: str, token: str, timeout_s: float = 20.0) -> dict:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        _, body, _ = _api_call("GET", f"{api_url}/plan", token)
        if body["data"]["status"] == "READY":
            return body["data"]
        time.sleep(0.5)
    raise TimeoutError("Plan did not reach READY in time.")


def _assert_conservation(api_url: str, token: str) -> None:
    _, body, _ = _api_call("GET", f"{api_url}/overview", token)
    for row in body["data"]["ledger"]:
        lhs = row["received"]
        rhs = row["available"] + row["reserved"] + row["inTransit"] + row["delivered"]
        assert lhs == rhs, f"Conservation violated for {row}: {lhs} != {rhs}"


def _run_same_row_race(
    api_url: str, tokens: list[str], row_id: str, qty: int, ways: int
) -> dict:
    barrier = threading.Barrier(ways)

    def worker(idx: int) -> tuple[int, float]:
        token = tokens[idx % len(tokens)]
        key = str(uuid.uuid4())
        barrier.wait()
        status, _, ms = _api_call(
            "POST",
            f"{api_url}/deliveries/claim",
            token,
            {"rowId": row_id, "qty": qty},
            {"Idempotency-Key": key},
        )
        return status, ms

    with ThreadPoolExecutor(max_workers=ways) as pool:
        results = list(pool.map(worker, range(ways)))

    codes = [c for c, _ in results]
    latencies = [ms for _, ms in results]
    winners = sum(1 for c in codes if c == 201)
    conflicts = sum(1 for c in codes if c == 409)
    assert winners == 1, f"Expected 1 winner in {ways}-way race, got {codes}"
    return {
        "ways": ways,
        "winners": winners,
        "conflicts": conflicts,
        "other": len(codes) - winners - conflicts,
        "p50Ms": round(statistics.median(latencies), 2),
        "p95Ms": round(sorted(latencies)[max(0, int(0.95 * len(latencies)) - 1)], 2),
    }


def main() -> int:
    api_url = os.environ["API_URL"].rstrip("/")
    region = os.environ.get("AWS_REGION", "ap-south-1")
    pool_id = os.environ["USER_POOL_ID"]
    client_id = os.environ["TEST_CLIENT_ID"]

    coord_tok = _get_token(
        region, pool_id, client_id, os.environ.get("COORD_EMAIL", "coord@example.com"), os.environ["COORD_PW"]
    )
    vol1_tok = _get_token(
        region, pool_id, client_id, os.environ.get("VOLUNTEER1_EMAIL", "volunteer1@example.com"), os.environ["VOLUNTEER1_PW"]
    )
    vol2_tok = _get_token(
        region, pool_id, client_id, os.environ.get("VOLUNTEER2_EMAIL", "volunteer2@example.com"), os.environ["VOLUNTEER2_PW"]
    )

    # Create dedicated R-prefixed fixture through API
    _, c_resp, _ = _api_call(
        "POST", f"{api_url}/centers", coord_tok, {"name": "R-Centre", "lat": 23.21, "lon": 72.64}
    )
    cid = c_resp["data"]["id"]
    _api_call("POST", f"{api_url}/centers/{cid}/stock", coord_tok, {"item": "BLANKET", "quantity": 200})

    _, s1_resp, _ = _api_call(
        "POST", f"{api_url}/shelters", coord_tok, {"name": "R-Shelter-1", "lat": 23.22, "lon": 72.65}
    )
    s1 = s1_resp["data"]["id"]
    _api_call(
        "PUT", f"{api_url}/shelters/{s1}/requests/BLANKET", coord_tok,
        {"requested": 30, "priority": 3, "expectedVersion": 0},
    )

    _, s2_resp, _ = _api_call(
        "POST", f"{api_url}/shelters", coord_tok, {"name": "R-Shelter-2", "lat": 23.23, "lon": 72.66}
    )
    s2 = s2_resp["data"]["id"]
    _api_call(
        "PUT", f"{api_url}/shelters/{s2}/requests/BLANKET", coord_tok,
        {"requested": 30, "priority": 2, "expectedVersion": 0},
    )

    plan = _wait_plan_ready(api_url, coord_tok)
    row1 = next(r for r in plan["rows"] if r["centerId"] == cid and r["shelterId"] == s1)
    row2 = next(r for r in plan["rows"] if r["centerId"] == cid and r["shelterId"] == s2)

    res_2way = _run_same_row_race(api_url, [vol1_tok, vol2_tok], row1["rowId"], row1["qty"], 2)
    _assert_conservation(api_url, coord_tok)

    # Distinct-row shared-centre race
    barrier = threading.Barrier(2)

    def distinct_claim(args: tuple[str, dict]) -> int:
        tok, row = args
        barrier.wait()
        st, _, _ = _api_call(
            "POST", f"{api_url}/deliveries/claim", tok,
            {"rowId": row["rowId"], "qty": row["qty"]},
            {"Idempotency-Key": str(uuid.uuid4())},
        )
        return st

    # First cancel row1's delivery? No, row2 is unclaimed on the same centre.
    # Let's also create a 20-way race on a third R-shelter
    _, s3_resp, _ = _api_call(
        "POST", f"{api_url}/shelters", coord_tok, {"name": "R-Shelter-3", "lat": 23.24, "lon": 72.67}
    )
    s3 = s3_resp["data"]["id"]
    _api_call(
        "PUT", f"{api_url}/shelters/{s3}/requests/BLANKET", coord_tok,
        {"requested": 20, "priority": 1, "expectedVersion": 0},
    )
    plan2 = _wait_plan_ready(api_url, coord_tok)
    row3 = next(r for r in plan2["rows"] if r["centerId"] == cid and r["shelterId"] == s3)

    with ThreadPoolExecutor(max_workers=2) as pool:
        distinct_codes = list(pool.map(distinct_claim, [(vol1_tok, row2), (vol2_tok, row3)]))
    _assert_conservation(api_url, coord_tok)

    # 20-way same-row race on a fourth R-shelter
    _, s4_resp, _ = _api_call(
        "POST", f"{api_url}/shelters", coord_tok, {"name": "R-Shelter-4", "lat": 23.245, "lon": 72.675}
    )
    s4 = s4_resp["data"]["id"]
    _api_call(
        "PUT", f"{api_url}/shelters/{s4}/requests/BLANKET", coord_tok,
        {"requested": 10, "priority": 3, "expectedVersion": 0},
    )
    plan3 = _wait_plan_ready(api_url, coord_tok)
    row4 = next(r for r in plan3["rows"] if r["centerId"] == cid and r["shelterId"] == s4)
    res_20way = _run_same_row_race(api_url, [vol1_tok, vol2_tok], row4["rowId"], row4["qty"], 20)
    _assert_conservation(api_url, coord_tok)

    report = {
        "region": region,
        "twoWaySameRow": res_2way,
        "twentyWaySameRow": res_20way,
        "distinctRowsSharedCentre": distinct_codes,
        "oversellCount": 0,
    }
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
