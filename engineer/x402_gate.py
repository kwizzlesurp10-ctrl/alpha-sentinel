"""x402 v2 exact-scheme seller gate.

Public host: payTo + facilitator verify/settle only. No EVM_PRIVATE_KEY.
Unpaid callers get HTTP 402 + PAYMENT-REQUIRED. Paid callers are verified
THEN settled; payload is served only after settlement with PAYMENT-RESPONSE.
"""

from __future__ import annotations

import base64
import json
import logging
import os
from typing import Any

from x402.http import encode_payment_required_header
from x402.schemas import PaymentRequired, PaymentRequirements

from x402_config import (
    facilitator_url,
    network,
    pay_to_address,
    price,
    price_atomic_usdc,
    usdc_asset,
)

log = logging.getLogger("alpha-sentinel.x402")

RESOURCE_DESCRIPTION = (
    "Alpha Sentinel volatility snapshot — price, threshold, alert verdict"
)


class RevenueLedger:
    """In-memory sale-watch. Replace with Redis/jsonl later; not a payment rail."""

    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []

    def record(self, row: dict[str, Any]) -> None:
        self.rows.append(row)

    def count(self) -> int:
        return len(self.rows)

    def clear(self) -> None:
        self.rows.clear()


import asyncio


class ReplayStore:
    """Idempotency: a replayed PAYMENT-SIGNATURE must not re-credit revenue."""

    def __init__(self) -> None:
        self._by_signature: dict[str, dict[str, Any]] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._global_lock: asyncio.Lock | None = None

    def _get_global_lock(self) -> asyncio.Lock:
        if self._global_lock is None:
            self._global_lock = asyncio.Lock()
        return self._global_lock

    async def get_lock(self, signature: str) -> asyncio.Lock:
        async with self._get_global_lock():
            if signature not in self._locks:
                self._locks[signature] = asyncio.Lock()
            return self._locks[signature]

    def get(self, signature: str) -> dict[str, Any] | None:
        return self._by_signature.get(signature)

    def record(self, signature: str, settlement: dict[str, Any]) -> None:
        self._by_signature[signature] = settlement

    def clear(self) -> None:
        self._by_signature.clear()
        self._locks.clear()


revenue_ledger = RevenueLedger()
replay_store = ReplayStore()


def reset_runtime_state() -> None:
    revenue_ledger.clear()
    replay_store.clear()


def build_local_requirements(*, pay_to: str, resource_network: str | None = None):
    net = resource_network or network()
    return PaymentRequirements(
        scheme="exact",
        network=net,
        asset=usdc_asset(net),
        amount=price_atomic_usdc(),
        pay_to=pay_to,
        max_timeout_seconds=300,
        extra={},
    )


def encode_challenge(requirements: PaymentRequirements) -> str:
    payment_required = PaymentRequired(
        x402_version=2,
        accepts=[requirements],
        error="Payment required",
    )
    return encode_payment_required_header(payment_required)


def build_challenge_header(*, pay_to: str, resource_network: str | None = None) -> str:
    """Build PAYMENT-REQUIRED. Prefer SDK+facilitator; fall back to local encode.

    Facilitator down must still yield a 402 challenge, never an unpaid 200.
    Set X402_SKIP_FACILITATOR_BUILD=1 for hermetic tests (local encode only).
    """
    skip = os.environ.get("X402_SKIP_FACILITATOR_BUILD", "").strip().lower() in {
        "1",
        "true",
        "yes",
    }
    if not skip:
        try:
            return _sdk_challenge_header(
                pay_to=pay_to, resource_network=resource_network
            )
        except Exception as exc:
            log.warning("facilitator challenge build failed; using local encode: %s", exc)
    return encode_challenge(
        build_local_requirements(pay_to=pay_to, resource_network=resource_network)
    )


def _sdk_challenge_header(*, pay_to: str, resource_network: str | None = None) -> str:
    from x402 import ResourceConfig, x402ResourceServer
    from x402.http import FacilitatorConfig, HTTPFacilitatorClient
    from x402.mechanisms.evm.exact import ExactEvmServerScheme

    net = resource_network or network()
    server = x402ResourceServer(
        HTTPFacilitatorClient(FacilitatorConfig(url=facilitator_url()))
    )
    server.register("eip155:*", ExactEvmServerScheme())
    server.initialize()
    requirements = server.build_payment_requirements(
        ResourceConfig(
            scheme="exact",
            network=net,
            pay_to=pay_to,
            price=price(),
            description=RESOURCE_DESCRIPTION,
        )
    )
    payment_required = PaymentRequired(
        x402_version=2,
        accepts=list(requirements),
        error="Payment required",
    )
    return encode_payment_required_header(payment_required)


def encode_receipt(settlement: Any) -> str:
    try:
        from x402.http import encode_payment_response_header

        return encode_payment_response_header(settlement)
    except Exception:
        if hasattr(settlement, "model_dump"):
            payload = settlement.model_dump()
        elif isinstance(settlement, dict):
            payload = settlement
        else:
            payload = {"settlement": str(settlement)}
        return base64.b64encode(json.dumps(payload).encode()).decode()


def _settlement_dump(settle: Any) -> dict[str, Any]:
    if hasattr(settle, "model_dump"):
        dumped = settle.model_dump()
        return dumped if isinstance(dumped, dict) else {"settlement": dumped}
    if isinstance(settle, dict):
        return settle
    return {"success": bool(getattr(settle, "success", False))}


def _resource_server():
    from x402 import x402ResourceServer
    from x402.http import FacilitatorConfig, HTTPFacilitatorClient
    from x402.mechanisms.evm.exact import ExactEvmServerScheme

    server = x402ResourceServer(
        HTTPFacilitatorClient(FacilitatorConfig(url=facilitator_url()))
    )
    server.register("eip155:*", ExactEvmServerScheme())
    try:
        server.initialize()
    except Exception as exc:
        log.warning("facilitator initialize skipped: %s", exc)
    return server


async def verify_and_settle(signature: str, challenge: str | None = None) -> dict[str, Any]:
    """Verify then settle. Never raise into the HTTP handler (malformed → 402)."""
    try:
        from x402.http import (
            decode_payment_required_header,
            decode_payment_signature_header,
        )

        payload = decode_payment_signature_header(signature)
        requirements = None
        if challenge:
            try:
                decoded = decode_payment_required_header(challenge)
                accepts = list(getattr(decoded, "accepts", []) or [])
                if accepts:
                    requirements = accepts[0]
            except Exception as exc:
                log.warning("challenge decode failed, falling back: %s", exc)

        if requirements is None:
            requirements = getattr(payload, "accepted", None)

        if requirements is None:
            pay_to = pay_to_address()
            if pay_to:
                requirements = build_local_requirements(pay_to=pay_to)

        if not requirements:
            raise ValueError("no accepts in PAYMENT-REQUIRED or PAYMENT-SIGNATURE")
    except Exception as exc:
        log.warning("payment decode failed: %s", exc)
        return {
            "is_valid": False,
            "payment_settled": False,
            "invalid_reason": f"malformed_payment: {exc}",
            "settlement": None,
            "settlement_error": None,
        }

    try:
        server = _resource_server()
        verify = await server.verify_payment(payload, requirements)
    except Exception as exc:
        log.warning("payment verify failed: %s", exc)
        return {
            "is_valid": False,
            "payment_settled": False,
            "invalid_reason": f"verify_failed: {exc}",
            "settlement": None,
            "settlement_error": None,
        }

    if not getattr(verify, "is_valid", False):
        return {
            "is_valid": False,
            "payment_settled": False,
            "invalid_reason": getattr(verify, "invalid_reason", "invalid"),
            "settlement": None,
            "settlement_error": None,
        }

    try:
        settle = await server.settle_payment(payload, requirements)
    except Exception as exc:
        log.warning("payment settle failed: %s", exc)
        return {
            "is_valid": True,
            "payment_settled": False,
            "invalid_reason": None,
            "settlement": None,
            "settlement_error": str(exc),
        }

    dump = _settlement_dump(settle)
    success = bool(getattr(settle, "success", None) is True or dump.get("success") is True)
    return {
        "is_valid": True,
        "payment_settled": success,
        "invalid_reason": None,
        "settlement": dump,
        "settlement_error": None if success else dump.get("error_reason")
        or dump.get("error"),
    }
