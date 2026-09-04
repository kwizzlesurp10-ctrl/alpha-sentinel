"""Seller-only x402 settings. Public host holds NO spend private key."""

from __future__ import annotations

import os

# Base mainnet USDC (eip155:8453). Do not use this asset on Sepolia.
USDC_BASE_MAINNET = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"
# Circle USDC on Base Sepolia (eip155:84532).
USDC_BASE_SEPOLIA = "0x036CbD53842c5426634e7929541eC276d1d6BcD4"

DEFAULT_NETWORK = "eip155:84532"
DEFAULT_FACILITATOR = "https://x402.org/facilitator"
DEFAULT_PRICE = "$0.01"
DEFAULT_PUBLIC_BASE = "http://127.0.0.1:8000"


def _env(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name)
    if value is None or not str(value).strip():
        return default
    return str(value).strip()


def pay_to_address() -> str | None:
    return _env("X402_PAY_TO_ADDRESS") or _env("X402_PAY_TO")


def network() -> str:
    return _env("X402_NETWORK", DEFAULT_NETWORK) or DEFAULT_NETWORK


def facilitator_url() -> str:
    return (
        _env("X402_FACILITATOR_URL")
        or _env("X402_FACILITATOR")
        or DEFAULT_FACILITATOR
    )


def price() -> str:
    raw = _env("X402_PRICE", DEFAULT_PRICE) or DEFAULT_PRICE
    if not raw.startswith("$"):
        return f"${raw}"
    return raw


def public_base_url() -> str:
    explicit = _env("PUBLIC_BASE_URL")
    if explicit:
        return explicit.rstrip("/")
    railway = _env("RAILWAY_PUBLIC_DOMAIN")
    if railway:
        host = railway.rstrip("/")
        if host.startswith("http://") or host.startswith("https://"):
            return host
        return f"https://{host}"
    return DEFAULT_PUBLIC_BASE


def wallet_configured() -> bool:
    """True only if a spend key leaked into this process. Seller must stay False."""
    return bool(_env("EVM_PRIVATE_KEY"))


def usdc_asset(net: str | None = None) -> str:
    net = net or network()
    if net == "eip155:8453":
        return USDC_BASE_MAINNET
    return USDC_BASE_SEPOLIA


def price_atomic_usdc(price_str: str | None = None) -> str:
    raw = (price_str or price()).lstrip("$").strip()
    try:
        atomic = int(round(float(raw) * 1_000_000))
    except ValueError:
        atomic = 10_000
    return str(atomic)
