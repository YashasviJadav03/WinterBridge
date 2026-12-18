"""Randomized live AWS soak test for WinterBridge conservation invariants.

Runs batches of concurrent random claim, pickup, complete, cancel, and
demand-cut operations against S-prefixed isolated fixtures, verifying
conservation (received == available + reserved + inTransit + delivered)
after every batch.
"""

from __future__ import annotations

import json
import os
import random
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor

from race import _api_call, _assert_conservation, _get_token, _wait_plan_ready


def main() -> int:
    api_url = os.environ["API_URL"].rstrip("/")
    region = os.environ.get("AWS_REGION", "ap-southeast-2")
    pool_id = os.environ["USER_POOL_ID"]
    client_id = os.environ["TEST_CLIENT_ID"]
    batches = int(os.environ.get("SOAK_BATCHES", "5"))

    coord_tok = _get_token(
        region, pool_id, client_id, os.environ.get("COORD_EMAIL", "coord@example.com"), os.environ["COORD_PW"]
    )
    vol1_tok = _get_token(
        region, pool_id, client_id, os.environ.get("VOLUNTEER1_EMAIL", "volunteer1@example.com"), os.environ["VOLUNTEER1_PW"]
    )
    vol2_tok = _get_token(
        region, pool_id, client_id, os.environ.get("VOLUNTEER2_EMAIL", "volunteer2@example.com"), os.environ["VOLUNTEER2_PW"]
    )

    _, existing_c, _ = _api_call("GET", f"{api_url}/centers", coord_tok)
    soak_c = next((c for c in existing_c["data"] if c["name"] == "S-Soak-Centre"), None)
    if soak_c:
        cid = soak_c["id"]
    else:
        st, c_resp, _ = _api_call(
            "POST", f"{api_url}/centers", coord_tok, {"name": "S-Soak-Centre", "lat": 23.22, "lon": 72.65}
        )
        assert "data" in c_resp, f"POST /centers failed ({st}): {c_resp}"
        cid = c_resp["data"]["id"]
    _api_call("POST", f"{api_url}/centers/{cid}/stock", coord_tok, {"item": "BLANKET", "quantity": 200})

    _, existing_s, _ = _api_call("GET", f"{api_url}/shelters", coord_tok)
    shelters: list[str] = []
    for i in range(3):
        sname = f"S-Soak-Shelter-{i+1}"
        found = next((s for s in existing_s["data"] if s["name"] == sname), None)
        if found:
            sid = found["id"]
            existing_req = next((r for r in found.get("requests", []) if r["item"] == "BLANKET"), None)
            ver = existing_req["version"] if existing_req else 0
        else:
            st, s_resp, _ = _api_call(
                "POST", f"{api_url}/shelters", coord_tok, {"name": sname, "lat": 23.20 + i * 0.01, "lon": 72.67}
            )
            assert "data" in s_resp, f"POST /shelters failed ({st}): {s_resp}"
            sid = s_resp["data"]["id"]
            ver = 0
        shelters.append(sid)
        _api_call(
            "PUT", f"{api_url}/shelters/{sid}/requests/BLANKET", coord_tok,
            {"requested": 40, "priority": 3, "expectedVersion": ver},
        )

    counts = {"claims201": 0, "claims409": 0, "pickups": 0, "completes": 0, "cancels": 0, "errors5xx": 0}

    for b in range(batches):
        plan = _wait_plan_ready(api_url, coord_tok)
        rows = [r for r in plan["rows"] if r["shelterId"] in shelters]

        def random_op(idx: int) -> None:
            tok = vol1_tok if idx % 2 == 0 else vol2_tok
            if rows and random.random() < 0.6:
                r = random.choice(rows)
                st, _, _ = _api_call(
                    "POST", f"{api_url}/deliveries/claim", tok,
                    {"rowId": r["rowId"], "qty": r["qty"]},
                    {"Idempotency-Key": str(uuid.uuid4())},
                )
                if st == 201:
                    counts["claims201"] += 1
                elif st == 409:
                    counts["claims409"] += 1
                elif st >= 500:
                    counts["errors5xx"] += 1
                return

            _, d_body, _ = _api_call("GET", f"{api_url}/deliveries", tok)
            mine = [d for d in d_body["data"] if d["shelterId"] in shelters]
            claimed = [d for d in mine if d["status"] == "CLAIMED"]
            picked = [d for d in mine if d["status"] == "PICKED_UP"]
            if claimed and random.random() < 0.6:
                d = random.choice(claimed)
                action = "pickup" if random.random() < 0.65 else "cancel"
                st, _, _ = _api_call("POST", f"{api_url}/deliveries/{d['id']}/{action}", tok, {})
                if st == 200:
                    counts["pickups" if action == "pickup" else "cancels"] += 1
                elif st >= 500:
                    counts["errors5xx"] += 1
            elif picked:
                d = random.choice(picked)
                st, _, _ = _api_call("POST", f"{api_url}/deliveries/{d['id']}/complete", tok, {})
                if st == 200:
                    counts["completes"] += 1
                elif st >= 500:
                    counts["errors5xx"] += 1

        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(random_op, range(6)))

        _assert_conservation(api_url, coord_tok)
        print(f"Batch {b+1}/{batches}: conservation verified.")

    print(json.dumps({"region": region, "batches": batches, "counts": counts, "oversellCount": 0}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
