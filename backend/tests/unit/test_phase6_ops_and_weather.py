"""Unit tests for Phase 6: EMF metrics and Open-Meteo weather advisory."""

from __future__ import annotations

import json
import sys
from decimal import Decimal
from pathlib import Path

import boto3
from botocore.stub import Stubber

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app import handler as handler_mod
from app.metrics import emit_emf
from app.store import serialize_item


def test_emit_emf_format(capsys) -> None:
    emit_emf("api", [("ClaimSuccess", 1, "Count")], fields={"requestId": "r-1", "token": "secret"})
    out = capsys.readouterr().out.strip()
    parsed = json.loads(out)
    assert parsed["_aws"]["CloudWatchMetrics"][0]["Namespace"] == "WinterBridge"
    assert parsed["Service"] == "api"
    assert parsed["ClaimSuccess"] == 1
    assert "token" not in parsed


def test_weather_refresh_caches_advisory(monkeypatch) -> None:
    monkeypatch.setenv("TABLE_NAME", "WinterBridgeTable")
    monkeypatch.setenv("WORKSPACE_ID", "demo")
    monkeypatch.setattr(
        handler_mod,
        "_fetch_open_meteo_low",
        lambda lat, lon: (Decimal("9.0"), "2026-12-18"),
    )

    ddb = boto3.client("dynamodb", region_name="ap-south-1")
    stubber = Stubber(ddb)
    stubber.add_response(
        "query",
        {"Items": [serialize_item({"PK": "WS#demo", "SK": "SHELTER#s01", "id": "s01", "lat": Decimal("23.20"), "lon": Decimal("72.67")})]},
    )
    stubber.add_response("put_item", {})

    ev = {
        "version": "2.0",
        "rawPath": "/weather/refresh",
        "requestContext": {
            "requestId": "r-w",
            "http": {"method": "POST", "path": "/weather/refresh"},
            "authorizer": {"jwt": {"claims": {"sub": "c1", "cognito:groups": ["coordinator"]}}},
        },
    }
    with stubber:
        res = handler_mod.handler(ev, ddb=ddb)
    assert res["statusCode"] == 200
    data = json.loads(res["body"])["data"]
    assert data[0]["lowC"] == 9.0
    assert data[0]["source"] == "Open-Meteo"
    assert data[0]["suggestedPriority"] == 3
