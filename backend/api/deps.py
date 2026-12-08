"""
Authentication dependency injection for FastAPI endpoints.
Provides get_current_user() to protect API routes.
"""

import os
import ipaddress
import logging
from typing import Optional
from fastapi import Depends, HTTPException, Request

logger = logging.getLogger(__name__)

# Dev mode: explicit opt-in via DEV_MODE=true (default off -> auth enforced)
DEV_MODE = os.getenv("DEV_MODE", "false").lower() == "true"


def _is_dev_allowed(host: str) -> bool:
    """Allow loopback + private/LAN addresses in dev mode.

    The mini-program simulator and a same-host web dev server reach the
    backend via the machine's LAN IP (e.g. 192.168.x.x), not 127.0.0.1.
    Permitting RFC1918/private addresses keeps local dev usable while still
    rejecting requests that originate from a public internet IP.
    """
    if not host:
        return False
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_private
    except ValueError:
        return False


async def get_current_user(request: Request) -> dict:
    """Extract and validate the current user from the request.

    Returns a user dict with at least 'user_id' and 'auth_type' keys.
    Raises HTTPException(401) if authentication fails.

    In dev mode (DEV_MODE=true), returns a mock user — but only for
    localhost clients, to avoid an unauthenticated remote bypass.
    """
    # Dev mode: allow localhost + LAN/private addresses (not public IPs)
    if DEV_MODE:
        client_host = request.client.host if request.client else ""
        xff = request.headers.get("x-forwarded-for", "")
        if not _is_dev_allowed(client_host):
            raise HTTPException(403, "Dev mode 仅允许本地/局域网访问")
        if xff:
            for h in xff.split(","):
                h = h.strip()
                if h and not _is_dev_allowed(h):
                    raise HTTPException(403, "Dev mode 仅允许本地/局域网访问")
        return {"user_id": "dev_user", "auth_type": "dev"}

    auth_header = request.headers.get("Authorization", "")
    token = auth_header.replace("Bearer ", "").strip() if auth_header.startswith("Bearer ") else ""

    if not token:
        raise HTTPException(401, "请先登录")

    from api.auth import validate_token
    session = await validate_token(token)
    if not session:
        raise HTTPException(401, "登录已过期，请重新登录")

    return {
        "user_id": session.get("user_id", session.get("openid", "")),
        "auth_type": session.get("auth_type", "unknown"),
        "phone": session.get("phone", ""),
    }


async def get_optional_user(request: Request) -> Optional[dict]:
    """Optional auth: returns user dict or None. Does not raise on failure."""
    try:
        return await get_current_user(request)
    except HTTPException:
        return None
