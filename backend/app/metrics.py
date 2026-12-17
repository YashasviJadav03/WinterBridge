"""CloudWatch Embedded Metric Format (EMF) and structured log helpers."""

from __future__ import annotations

import json
import sys
import time
from typing import Any


def emit_emf(
    service: str,
    metrics: list[tuple[str, float | int, str]],
    fields: dict[str, Any] | None = None,
) -> None:
    """Emit one CloudWatch EMF JSON line to stdout (no extra SDK calls)."""
    payload: dict[str, Any] = {
        "_aws": {
            "Timestamp": int(time.time() * 1000),
            "CloudWatchMetrics": [
                {
                    "Namespace": "WinterBridge",
                    "Dimensions": [["Service"]],
                    "Metrics": [
                        {"Name": name, "Unit": unit} for name, _, unit in metrics
                    ],
                }
            ],
        },
        "Service": service,
    }
    for name, value, _ in metrics:
        payload[name] = value
    if fields:
        for k, v in fields.items():
            if k.lower() not in ("authorization", "token", "password", "body"):
                payload[k] = v
    print(json.dumps(payload, separators=(",", ":")), file=sys.stdout, flush=True)


def log_structured(
    request_id: str, event_type: str, outcome: str, latency_ms: float
) -> None:
    """Emit a redacted structured log line."""
    print(
        json.dumps(
            {
                "requestId": request_id,
                "eventType": event_type,
                "outcome": outcome,
                "latencyMs": round(latency_ms, 2),
            },
            separators=(",", ":"),
        ),
        file=sys.stdout,
        flush=True,
    )
