"""Hermetic x402 tests: no live chain, no mainnet spend.

Facilitator URL points at a closed port so SDK initialize cannot phone home.
Unpaid 402 uses the local PaymentRequirements encode fallback.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ENGINEER = ROOT / "engineer"
if str(ENGINEER) not in sys.path:
    sys.path.insert(0, str(ENGINEER))

TEST_PAY_TO = "0x0d25A44f74868eCE53B305C97139CF4B62963410"

os.environ["X402_PAY_TO_ADDRESS"] = TEST_PAY_TO
os.environ["X402_NETWORK"] = "eip155:84532"
os.environ["X402_PRICE"] = "$0.01"
os.environ["X402_FACILITATOR_URL"] = "http://127.0.0.1:1"
os.environ["X402_SKIP_FACILITATOR_BUILD"] = "1"
os.environ["PUBLIC_BASE_URL"] = "http://testserver"
os.environ.pop("EVM_PRIVATE_KEY", None)


@pytest.fixture
def pay_to() -> str:
    return TEST_PAY_TO


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    import app as seller
    import x402_gate

    x402_gate.reset_runtime_state()
    with TestClient(seller.app) as test_client:
        yield test_client
    x402_gate.reset_runtime_state()
