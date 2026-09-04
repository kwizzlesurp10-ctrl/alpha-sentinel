"""Alpha Sentinel FastAPI seller — x402-payable volatility snapshot.

Telegram long-poll stays in bot.py / main.py. This process is request/response
only and must never hold a spend private key.
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

_curr_dir = Path(__file__).resolve().parent
if (_curr_dir / "snapshot.py").exists():
    if str(_curr_dir) not in sys.path:
        sys.path.insert(0, str(_curr_dir))
else:
    _fallback_path = os.getenv("ENGINEER_MODULE_PATH", "")
    if _fallback_path:
        _fallback = Path(_fallback_path)
        if _fallback.exists() and str(_fallback) not in sys.path:
            sys.path.insert(0, str(_fallback))

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from snapshot import live_snapshot, sample_snapshot
from x402_config import (
    facilitator_url,
    network,
    pay_to_address,
    price,
    public_base_url,
    usdc_asset,
    wallet_configured,
)
from x402_gate import (
    RESOURCE_DESCRIPTION,
    build_challenge_header,
    encode_receipt,
    replay_store,
    revenue_ledger,
    verify_and_settle,
)

log = logging.getLogger("alpha-sentinel")

app = FastAPI(
    title="Alpha Sentinel",
    description="Volatility snapshot seller over x402 (USDC, exact scheme).",
    version="0.1.0",
)

EXPOSE_HEADERS = "PAYMENT-REQUIRED,PAYMENT-RESPONSE"

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["PAYMENT-REQUIRED", "PAYMENT-RESPONSE"],
)


def _paid_resource_url() -> str:
    return f"{public_base_url()}/v1/volatility-snapshot"


def _challenge_or_unavailable(pay_to: str) -> JSONResponse | str:
    try:
        return build_challenge_header(pay_to=pay_to)
    except Exception:
        log.warning("cannot build PAYMENT-REQUIRED challenge", exc_info=True)
        return JSONResponse(
            status_code=503,
            headers={"Retry-After": "30"},
            content={
                "error": "challenge_unavailable",
                "detail": "retry shortly",
            },
        )


@app.get("/health")
async def health() -> dict:
    return {
        "status": "ok",
        "service": "alpha-sentinel",
        "wallet_configured": wallet_configured(),
        "pay_to_configured": bool(pay_to_address()),
        "x402_network": network(),
        "x402_facilitator": facilitator_url(),
        "x402_price": price(),
    }


@app.get("/v1/volatility-snapshot/sample")
async def volatility_snapshot_sample() -> JSONResponse:
    body = sample_snapshot()
    body["paid_endpoint"] = _paid_resource_url()
    body["x402_price"] = price()
    return JSONResponse(content=body)


@app.get("/v1/volatility-snapshot")
async def volatility_snapshot(request: Request) -> JSONResponse:
    pay_to = pay_to_address()
    if not pay_to:
        return JSONResponse(
            status_code=503,
            content={
                "error": "seller_not_configured",
                "detail": "X402_PAY_TO_ADDRESS unset",
            },
        )

    signature = request.headers.get("PAYMENT-SIGNATURE") or request.headers.get(
        "X-PAYMENT"
    )
    if not signature:
        challenge = _challenge_or_unavailable(pay_to)
        if isinstance(challenge, JSONResponse):
            return challenge
        return JSONResponse(
            status_code=402,
            content={
                "error": "payment_required",
                "resource": _paid_resource_url(),
                "price": price(),
                "network": network(),
                "pay_to": pay_to,
                "description": RESOURCE_DESCRIPTION,
                "sample_url": f"{public_base_url()}/v1/volatility-snapshot/sample",
                "how_to_pay": (
                    "Retry with PAYMENT-SIGNATURE header (x402 v2); "
                    "requirements are in the PAYMENT-REQUIRED response header."
                ),
            },
            headers={
                "PAYMENT-REQUIRED": challenge,
                "Access-Control-Expose-Headers": EXPOSE_HEADERS,
            },
        )

    async with await replay_store.get_lock(signature):
        prior = replay_store.get(signature)
        if prior is not None:
            body = live_snapshot()
            body["payment_settled"] = True
            body["already_settled"] = True
            return JSONResponse(
                content=body,
                headers={
                    "PAYMENT-RESPONSE": encode_receipt(prior),
                    "Access-Control-Expose-Headers": EXPOSE_HEADERS,
                },
            )

        challenge = _challenge_or_unavailable(pay_to)
        if isinstance(challenge, JSONResponse):
            return challenge
        result = await verify_and_settle(signature, challenge)
        if not result["is_valid"] or not result["payment_settled"]:
            challenge = _challenge_or_unavailable(pay_to)
            headers = {"Access-Control-Expose-Headers": EXPOSE_HEADERS}
            if not isinstance(challenge, JSONResponse):
                headers["PAYMENT-REQUIRED"] = challenge
            return JSONResponse(
                status_code=402,
                content={
                    "error": "payment_invalid",
                    "invalid_reason": result.get("invalid_reason"),
                    "settlement_error": result.get("settlement_error"),
                },
                headers=headers,
            )

        settlement = result.get("settlement") or {}
        replay_store.record(signature, settlement)
        revenue_ledger.record(
            {
                "product_id": "volatility-snapshot",
                "amount": price(),
                "network": network(),
                "pay_to": pay_to,
                "settlement": settlement,
            }
        )

        body = live_snapshot()
        body["payment_settled"] = True
        body["already_settled"] = False
        return JSONResponse(
            content=body,
            headers={
                "PAYMENT-RESPONSE": encode_receipt(settlement),
                "Access-Control-Expose-Headers": EXPOSE_HEADERS,
            },
        )


@app.get("/.well-known/x402")
async def well_known_x402() -> dict:
    pay_to = pay_to_address()
    net = network()
    base = public_base_url()
    paid = f"{base}/v1/volatility-snapshot"
    return {
        "version": 1,
        "x402_version": 2,
        "service": "alpha-sentinel",
        "base_url": base,
        "networks": [net],
        "asset": usdc_asset(net),
        "payTo": pay_to,
        "payment_header": "PAYMENT-SIGNATURE",
        "challenge_header": "PAYMENT-REQUIRED",
        "receipt_header": "PAYMENT-RESPONSE",
        "resources": [paid] if pay_to else [],
        "resource_details": [
            {
                "url": paid,
                "method": "GET",
                "price": price(),
                "network": net,
                "name": "Alpha Sentinel volatility snapshot",
                "what": RESOURCE_DESCRIPTION,
                "params": {},
            },
            {
                "url": f"{base}/v1/volatility-snapshot/sample",
                "method": "GET",
                "price": "free",
                "network": None,
                "name": "Volatility snapshot (free sample)",
                "what": "Fixed-price shape sample. Paid live snapshot requires x402.",
                "params": {},
            },
        ],
        "docs": f"{base}/.well-known/funding.json",
    }


@app.get("/.well-known/funding.json")
async def well_known_funding() -> dict:
    pay_to = pay_to_address()
    net = network()
    asset = usdc_asset(net)
    base = public_base_url()
    return {
        "schema_version": "1.0.0",
        "legal": (
            "Payment for a delivered volatility snapshot. Not a token, "
            "not equity, not a raise."
        ),
        "network": net,
        "asset": asset,
        "assetSymbol": "USDC",
        "payTo": pay_to,
        "machineCashier": {
            "examplePaid": f"{base}/v1/volatility-snapshot",
            "exampleFreeSample": f"{base}/v1/volatility-snapshot/sample",
            "protocol": "x402-v2",
            "note": (
                "Unpaid GET → 402 PAYMENT-REQUIRED; paid retry settles USDC to payTo."
            ),
        },
    }
