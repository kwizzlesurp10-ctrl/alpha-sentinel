"""Volatility snapshot shared by the paid HTTP SKU.

Threshold matches engineer/main.py (59000). Telegram loops stay independent;
this module is the machine-payable product.
"""

from __future__ import annotations

import random
from datetime import UTC, datetime
from typing import Any

THRESHOLD = 59000.0
PRICE_LOW = 50000.0
PRICE_HIGH = 60000.0
SAMPLE_PRICE = 55555.0


def ingest_price() -> float:
    return random.uniform(PRICE_LOW, PRICE_HIGH)


def build_snapshot(price: float | None = None) -> dict[str, Any]:
    value = SAMPLE_PRICE if price is None else float(price)
    return {
        "price": value,
        "threshold": THRESHOLD,
        "alert": value > THRESHOLD,
        "ts": datetime.now(UTC).isoformat(),
    }


def live_snapshot() -> dict[str, Any]:
    return build_snapshot(ingest_price())


def sample_snapshot() -> dict[str, Any]:
    body = build_snapshot(SAMPLE_PRICE)
    body["sample"] = True
    body["note"] = (
        "Free shape sample. Live snapshot requires x402 payment at "
        "GET /v1/volatility-snapshot."
    )
    return body
