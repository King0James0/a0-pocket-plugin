"""The phone contract's version handshake. Standard library only (no Agent Zero import), so it is
tested on its own. The routes, their inputs and their answers are written in CONTRACT.md; the
version below must match the version line there (tests/smoke_contract.py checks it)."""

from __future__ import annotations

CONTRACT_VERSION = "1.0"
HEADER = "X-A0Pocket-Contract"


def parse(value: str | None) -> tuple[int, int] | None:
    """'1.0' -> (1, 0). Anything else -> None."""
    if not value:
        return None
    parts = value.strip().split(".")
    if len(parts) != 2 or not all(p.isdigit() for p in parts):
        return None
    return int(parts[0]), int(parts[1])


def check(value: str | None, plugin_version: str, discovery: bool = False) -> dict | None:
    """None when the app may use this route. Otherwise the error: status, code, message, and both
    versions, so the app can tell the user what to update.

    A discovery route (health) answers a caller that sends no header, so a browser or a script can
    read the versions; every other route needs the header."""
    server = parse(CONTRACT_VERSION)
    extra = {"server_contract": CONTRACT_VERSION, "plugin_version": plugin_version}
    if not value:
        if discovery:
            return None
        return {
            "status": 400,
            "code": "contract_missing",
            "message": (
                f"This call needs the {HEADER} header. This server speaks contract "
                f"{CONTRACT_VERSION} (A0 Pocket plugin {plugin_version}). Update the A0 Pocket app."
            ),
            **extra,
        }
    client = parse(value)
    if client is None:
        return {
            "status": 400,
            "code": "contract_invalid",
            "message": (
                f"The {HEADER} header must look like 1.0. This server speaks contract "
                f"{CONTRACT_VERSION} (A0 Pocket plugin {plugin_version})."
            ),
            "client_contract": value[:20],
            **extra,
        }
    if client[0] == server[0]:
        return None
    if client[0] < server[0]:
        message = (
            f"The app speaks contract {value}; this server's A0 Pocket plugin {plugin_version} "
            f"speaks contract {CONTRACT_VERSION}. Update the A0 Pocket app."
        )
    else:
        message = (
            f"The app speaks contract {value}; this server's A0 Pocket plugin {plugin_version} "
            f"speaks contract {CONTRACT_VERSION}. Update the A0 Pocket plugin in Agent Zero."
        )
    return {
        "status": 409,
        "code": "contract_mismatch",
        "message": message,
        "client_contract": value,
        **extra,
    }
