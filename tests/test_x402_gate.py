"""Drive the shipped FastAPI seller: unpaid 402, paid 200, replay, facilitator down."""

from __future__ import annotations

import base64

from x402.http import decode_payment_required_header

from snapshot import SAMPLE_PRICE, THRESHOLD
from x402_config import USDC_BASE_SEPOLIA, public_base_url


def test_public_base_url_prefers_railway_domain(monkeypatch) -> None:
    monkeypatch.delenv("PUBLIC_BASE_URL", raising=False)
    monkeypatch.setenv("RAILWAY_PUBLIC_DOMAIN", "alpha-sentinel.up.railway.app")
    assert public_base_url() == "https://alpha-sentinel.up.railway.app"


def test_health_seller_has_pay_to_and_no_spend_key(client) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "alpha-sentinel"
    assert body["pay_to_configured"] is True
    assert body["wallet_configured"] is False
    assert body["x402_network"] == "eip155:84532"


def test_sample_is_free_and_matches_threshold(client) -> None:
    response = client.get("/v1/volatility-snapshot/sample")
    assert response.status_code == 200
    assert "PAYMENT-REQUIRED" not in response.headers
    body = response.json()
    assert body["sample"] is True
    assert body["price"] == SAMPLE_PRICE
    assert body["threshold"] == THRESHOLD
    assert body["alert"] is False
    assert body["paid_endpoint"].endswith("/v1/volatility-snapshot")


def test_unpaid_snapshot_always_402_with_payment_required(client, pay_to) -> None:
    response = client.get("/v1/volatility-snapshot")
    assert response.status_code == 402
    assert "PAYMENT-REQUIRED" in response.headers
    body = response.json()
    assert body["error"] == "payment_required"
    assert body["pay_to"] == pay_to
    assert body["price"] == "$0.01"
    assert body["network"] == "eip155:84532"
    assert "alert" not in body

    decoded = decode_payment_required_header(response.headers["PAYMENT-REQUIRED"])
    accept = decoded.accepts[0]
    assert accept.scheme == "exact"
    assert accept.network == "eip155:84532"
    assert accept.pay_to.lower() == pay_to.lower()
    assert accept.asset == USDC_BASE_SEPOLIA
    assert accept.amount == "10000"


def test_well_known_x402_lists_paid_resource(client, pay_to) -> None:
    response = client.get("/.well-known/x402")
    assert response.status_code == 200
    body = response.json()
    assert body["x402_version"] == 2
    assert body["payment_header"] == "PAYMENT-SIGNATURE"
    assert body["challenge_header"] == "PAYMENT-REQUIRED"
    assert body["receipt_header"] == "PAYMENT-RESPONSE"
    assert body["payTo"] == pay_to
    assert body["asset"] == USDC_BASE_SEPOLIA
    assert any(url.endswith("/v1/volatility-snapshot") for url in body["resources"])


def test_well_known_funding_json_documents_pay_to(client, pay_to) -> None:
    response = client.get("/.well-known/funding.json")
    assert response.status_code == 200
    body = response.json()
    assert body["schema_version"] == "1.0.0"
    assert body["assetSymbol"] == "USDC"
    assert body["payTo"] == pay_to
    assert body["asset"] == USDC_BASE_SEPOLIA
    assert body["network"] == "eip155:84532"
    assert body["machineCashier"]["protocol"] == "x402-v2"


def test_malformed_signature_is_402_not_500(client) -> None:
    response = client.get(
        "/v1/volatility-snapshot",
        headers={"PAYMENT-SIGNATURE": "e30="},
    )
    assert response.status_code == 402
    assert response.status_code != 500
    body = response.json()
    assert body["error"] == "payment_invalid"
    assert str(body.get("invalid_reason") or "").startswith("malformed_payment")


def test_x_payment_alias_is_accepted_as_signature_header(client) -> None:
    response = client.get(
        "/v1/volatility-snapshot",
        headers={"X-PAYMENT": "e30="},
    )
    assert response.status_code == 402
    assert response.json()["error"] == "payment_invalid"


def test_facilitator_down_still_402_never_unpaid_200(client, monkeypatch) -> None:
    import x402_gate

    def boom(**kwargs):
        raise ConnectionError("facilitator down")

    monkeypatch.setenv("X402_SKIP_FACILITATOR_BUILD", "0")
    monkeypatch.setattr(x402_gate, "_sdk_challenge_header", boom)
    response = client.get("/v1/volatility-snapshot")
    assert response.status_code == 402
    assert "PAYMENT-REQUIRED" in response.headers
    assert response.json()["error"] == "payment_required"
    decoded = decode_payment_required_header(response.headers["PAYMENT-REQUIRED"])
    assert decoded.accepts[0].scheme == "exact"


def test_paid_path_200_with_receipt_after_verify_and_settle(
    client, monkeypatch
) -> None:
    import app as seller

    settlement = {"success": True, "transaction": "0xabc123"}

    async def fake_settle(signature: str, challenge: str | None = None) -> dict:
        assert signature
        return {
            "is_valid": True,
            "payment_settled": True,
            "invalid_reason": None,
            "settlement": settlement,
            "settlement_error": None,
        }

    monkeypatch.setattr(seller, "verify_and_settle", fake_settle)
    response = client.get(
        "/v1/volatility-snapshot",
        headers={"PAYMENT-SIGNATURE": base64.b64encode(b"ok-sig").decode()},
    )
    assert response.status_code == 200
    assert "PAYMENT-RESPONSE" in response.headers
    body = response.json()
    assert body["payment_settled"] is True
    assert body["already_settled"] is False
    assert "price" in body
    assert body["threshold"] == THRESHOLD
    assert isinstance(body["alert"], bool)


def test_replay_same_signature_does_not_double_count_revenue(
    client, monkeypatch
) -> None:
    import app as seller
    import x402_gate

    settlement = {"success": True, "transaction": "0xreplay"}
    calls = {"n": 0}

    async def fake_settle(signature: str, challenge: str | None = None) -> dict:
        calls["n"] += 1
        return {
            "is_valid": True,
            "payment_settled": True,
            "invalid_reason": None,
            "settlement": settlement,
            "settlement_error": None,
        }

    monkeypatch.setattr(seller, "verify_and_settle", fake_settle)
    header = {"PAYMENT-SIGNATURE": base64.b64encode(b"replay-sig").decode()}

    first = client.get("/v1/volatility-snapshot", headers=header)
    second = client.get("/v1/volatility-snapshot", headers=header)

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["already_settled"] is False
    assert second.json()["already_settled"] is True
    assert "PAYMENT-RESPONSE" in second.headers
    assert calls["n"] == 1
    assert x402_gate.revenue_ledger.count() == 1


def test_cors_preflight_and_headers(client) -> None:
    response = client.options(
        "/v1/volatility-snapshot",
        headers={
            "Origin": "https://example.com",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "PAYMENT-SIGNATURE",
        },
    )
    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") in ["*", "https://example.com"]

    get_resp = client.get("/v1/volatility-snapshot", headers={"Origin": "https://example.com"})
    assert "PAYMENT-REQUIRED" in get_resp.headers.get("access-control-expose-headers", "")


def test_unset_pay_to_returns_503(client, monkeypatch) -> None:
    import app as seller

    monkeypatch.setattr(seller, "pay_to_address", lambda: None)
    response = client.get("/v1/volatility-snapshot")
    assert response.status_code == 503
    assert response.json()["error"] == "seller_not_configured"
