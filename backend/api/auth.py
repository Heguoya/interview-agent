"""
Auth API — WeChat mini-program login and session management.
Supported login methods: WeChat (wx-login) + Guest (frontend skip).
Phone/SMS login is intentionally omitted to avoid coupling to an external
SMS provider (extra system + cost + complexity).

Session persistence: SQLite via db.models.Session (survives restart).
In-memory cache kept for fast token validation, DB as source of truth.
"""

import uuid
import time
import logging
from datetime import datetime
from db.utils import utcnow
from fastapi import APIRouter, HTTPException, Request, Depends
from pydantic import BaseModel, Field
from typing import Optional

from rate_limiter import rate_limit_auth

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth", tags=["auth"])


# --- Request / Response models ---

class WxLoginRequest(BaseModel):
    code: str = Field(..., min_length=1, max_length=200)


class WxLoginResponse(BaseModel):
    token: str
    openid: str = ""
    nickname: str = ""
    avatar: str = ""


# --- Session storage (Redis primary, in-memory fallback, DB is source of truth) ---
# Layout follows the orchestrator's established pattern: Redis holds the shared
# session state with a TTL; an in-memory dict mirrors it for graceful fallback
# when Redis is unavailable; PostgreSQL (db.models.Session) is the durable source
# of truth across restarts.
import json

_sessions_cache: dict = {}      # token -> session dict (fallback mirror)
_session_ttl = 86400 * 7        # 7 days (idle timeout)
_cache_loaded = False

# Shared Redis client, wired by main.py lifespan via set_redis_client().
# None => operate in pure in-memory + DB fallback mode (single-instance / CI).
_redis_client = None
_SESSION_KEY_PREFIX = "sess:"


def set_redis_client(client):
    """Wire the shared Redis client (or None) for session storage."""
    global _redis_client
    _redis_client = client


def _session_json(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False)


async def _set_session(token: str, session_data: dict):
    """Persist a session: Redis (with TTL) + in-memory mirror for fallback."""
    _sessions_cache[token] = session_data
    if _redis_client is not None:
        try:
            await _redis_client.setex(
                f"{_SESSION_KEY_PREFIX}{token}", _session_ttl,
                _session_json(session_data),
            )
        except Exception as e:
            logger.warning("[auth] redis set failed (in-memory fallback active): %s", e)


async def _get_session(token: str) -> Optional[dict]:
    """Read a session, honoring idle TTL. Redis primary, in-memory fallback."""
    if _redis_client is not None:
        try:
            raw = await _redis_client.get(f"{_SESSION_KEY_PREFIX}{token}")
            if raw is None:
                return None
            if isinstance(raw, bytes):
                raw = raw.decode("utf-8")
            session = json.loads(raw)
            if time.time() - session.get("last_active", 0) > _session_ttl:
                await _redis_client.delete(f"{_SESSION_KEY_PREFIX}{token}")
                _sessions_cache.pop(token, None)
                return None
            # Idle refresh: keep active users logged in, reset TTL.
            session["last_active"] = time.time()
            await _redis_client.setex(
                f"{_SESSION_KEY_PREFIX}{token}", _session_ttl,
                _session_json(session),
            )
            _sessions_cache[token] = session
            return session
        except Exception as e:
            logger.warning("[auth] redis get failed (in-memory fallback): %s", e)
    # Fallback: in-memory dict (unchanged single-instance behavior).
    session = _sessions_cache.get(token)
    if not session:
        return None
    if time.time() - session["last_active"] > _session_ttl:
        _sessions_cache.pop(token, None)
        return None
    session["last_active"] = time.time()
    return session


async def _del_session(token: str):
    """Invalidate a session in both Redis and the in-memory mirror."""
    _sessions_cache.pop(token, None)
    if _redis_client is not None:
        try:
            await _redis_client.delete(f"{_SESSION_KEY_PREFIX}{token}")
        except Exception as e:
            logger.warning("[auth] redis delete failed: %s", e)


async def _load_sessions_cache():
    """Load all non-expired sessions from DB into Redis + in-memory cache at startup."""
    global _cache_loaded
    if _cache_loaded:
        return
    try:
        from db.database import _SessionLocal
        from db.models import Session as SessionModel
        from sqlalchemy import select
        if _SessionLocal is None:
            _cache_loaded = True
            return
        async with _SessionLocal() as session:
            result = await session.execute(select(SessionModel))
            for row in result.scalars():
                last_active = row.last_active.timestamp() if row.last_active else 0
                if time.time() - last_active >= _session_ttl:
                    continue
                sd = {
                    "user_id": row.user_id,
                    "auth_type": row.auth_type,
                    "phone": row.phone or "",
                    "openid": row.openid or "",
                    "created_at": row.created_at.timestamp() if row.created_at else time.time(),
                    "last_active": last_active,
                }
                _sessions_cache[row.token] = sd
                if _redis_client is not None:
                    try:
                        await _redis_client.setex(
                            f"{_SESSION_KEY_PREFIX}{row.token}", _session_ttl,
                            _session_json(sd),
                        )
                    except Exception as e:
                        logger.warning("[auth] redis warm-set failed: %s", e)
        _cache_loaded = True
        logger.info("[auth] loaded %d sessions (redis=%s)", len(_sessions_cache),
                    _redis_client is not None)
    except Exception as e:
        logger.warning("[auth] failed to load sessions cache: %s", e)


async def _persist_session(token: str, session_data: dict):
    """Write session to DB (upsert)."""
    try:
        from db.database import _SessionLocal
        from db.models import Session as SessionModel, User
        from sqlalchemy import select
        if _SessionLocal is None:
            return
        async with _SessionLocal() as db_session:
            # Upsert user
            user_id = session_data["user_id"]
            existing_user = await db_session.execute(select(User).where(User.id == user_id))
            user = existing_user.scalars().first()
            if user is None:
                user = User(id=user_id, auth_type=session_data.get("auth_type", ""),
                           phone=session_data.get("phone", ""))
                db_session.add(user)
            else:
                user.last_login_at = utcnow()
                if session_data.get("phone"):
                    user.phone = session_data["phone"]

            # Upsert session
            existing = await db_session.execute(
                select(SessionModel).where(SessionModel.token == token)
            )
            sess = existing.scalars().first()
            if sess is None:
                sess = SessionModel(token=token)
                db_session.add(sess)
            sess.user_id = user_id
            sess.auth_type = session_data.get("auth_type", "")
            sess.phone = session_data.get("phone", "")
            sess.openid = session_data.get("openid", "")
            sess.last_active = utcnow()
            await db_session.commit()
    except Exception as e:
        logger.warning("[auth] failed to persist session: %s", e)


def _generate_token() -> str:
    return str(uuid.uuid4()).replace("-", "")


# --- WeChat login ---

def _get_wx_openid(code: str) -> Optional[str]:
    """Exchange wx code for openid via WeChat API.

    Security model:
    - Production (DEV_MODE off, the default): WX_APPID/WX_SECRET MUST be set
      and valid. Missing credentials => refuse login (return None). Previously
      this branch silently returned a mock openid, which meant ANY code
      (even attacker-supplied) was accepted — a full auth bypass.
    - Dev mode (DEV_MODE on): if credentials are absent, return a mock openid
      so local development can proceed without a real WeChat app.
    """
    import os
    from api.deps import DEV_MODE
    appid = os.getenv("WX_APPID", "")
    secret = os.getenv("WX_SECRET", "")

    if not appid or not secret:
        if DEV_MODE:
            logger.info("[DEV] WX login mock openid (no creds), code=%s...", code[:8])
            return f"dev_openid_{code[:16]}"
        # Production without credentials: refuse rather than bypass auth.
        logger.error("WX login refused: WX_APPID/WX_SECRET not configured (non-dev env)")
        raise HTTPException(503, "微信登录服务未配置，请联系管理员")

    try:
        import requests as http_requests
        url = (
            f"https://api.weixin.qq.com/sns/jscode2session"
            f"?appid={appid}&secret={secret}"
            f"&js_code={code}&grant_type=authorization_code"
        )
        resp = http_requests.get(url, timeout=10)
        data = resp.json()
        if "openid" in data:
            return data["openid"]
        logger.error("WX login failed: %s", data)
        return None
    except Exception as e:
        logger.error("WX login request failed: %s", e)
        return None


def _get_wx_h5_info(code: str) -> Optional[dict]:
    """Exchange OAuth2 code for access_token, openid, and unionid via WeChat
    公众号 H5 web authorization (snsapi_userinfo scope).

    Returns dict with keys ``openid``, ``unionid``, ``access_token`` if
    successful, or None on failure. ``unionid`` may be absent if the WeChat
    Open Platform binding is not configured; the caller falls back to openid.
    """
    import os
    from api.deps import DEV_MODE
    appid = os.getenv("WX_APPID", "")
    secret = os.getenv("WX_SECRET", "")

    if not appid or not secret:
        if DEV_MODE:
            logger.info("[DEV] WX H5 login mock (no creds), code=%s...", code[:8])
            return {
                "openid": f"dev_h5_openid_{code[:16]}",
                "unionid": f"dev_h5_unionid_{code[:16]}",
                "access_token": "dev_mock_token",
            }
        logger.error("WX H5 login refused: WX_APPID/WX_SECRET not configured")
        raise HTTPException(503, "微信登录服务未配置，请联系管理员")

    try:
        import requests as http_requests
        url = (
            "https://api.weixin.qq.com/sns/oauth2/access_token"
            f"?appid={appid}&secret={secret}"
            f"&code={code}&grant_type=authorization_code"
        )
        resp = http_requests.get(url, timeout=10)
        data = resp.json()
        if "openid" in data:
            return {
                "openid": data["openid"],
                "unionid": data.get("unionid", ""),
                "access_token": data.get("access_token", ""),
            }
        logger.error("WX H5 login failed: %s", data)
        return None
    except Exception as e:
        logger.error("WX H5 login request failed: %s", e)
        return None


@router.post("/wx-login")
async def wx_login(req: WxLoginRequest, _: None = Depends(rate_limit_auth)):
    """WeChat mini-program login."""
    openid = _get_wx_openid(req.code)
    if not openid:
        raise HTTPException(401, "微信登录失败，请重试")

    token = _generate_token()
    session_data = {
        "openid": openid,
        "user_id": openid,
        "auth_type": "wechat",
        "created_at": time.time(),
        "last_active": time.time(),
    }
    await _set_session(token, session_data)
    await _persist_session(token, session_data)

    return {
        "token": token,
        "openid": openid[:8] + "***",  # Mask openid for privacy
    }


@router.post("/wx-h5-login")
async def wx_h5_login(req: WxLoginRequest, _: None = Depends(rate_limit_auth)):
    """公众号H5 OAuth2 网页授权登录（snsapi_userinfo 作用域）。

    前端应先跳转微信 OAuth2 授权页：
      https://open.weixin.qq.com/connect/oauth2/authorize
        ?appid={APPID}&redirect_uri={REDIRECT_URI}
        &response_type=code&scope=snsapi_userinfo&state=STATE#wechat_redirect
    用户授权后微信携带 code 参数回调 redirect_uri，前端再将 code 传入本接口。
    """
    wx_info = _get_wx_h5_info(req.code)
    if not wx_info:
        raise HTTPException(401, "微信 H5 登录失败，请重试")

    # UnionID is the cross-platform identity key (shared across 公众号 + 小程序
    # when both are bound to the same WeChat Open Platform account).
    # Fall back to openid if unionid is absent.
    user_id = wx_info.get("unionid") or wx_info["openid"]
    openid = wx_info["openid"]

    token = _generate_token()
    session_data = {
        "openid": openid,
        "unionid": wx_info.get("unionid", ""),
        "user_id": user_id,
        "auth_type": "wechat_h5",
        "created_at": time.time(),
        "last_active": time.time(),
    }
    await _set_session(token, session_data)
    await _persist_session(token, session_data)

    return {
        "token": token,
        "openid": openid[:8] + "***",
        "auth_type": "wechat_h5",
    }


# --- Session management ---

@router.post("/refresh")
async def refresh_session(token: str, _: None = Depends(rate_limit_auth)):
    """Refresh session token expiry."""
    session = await validate_token(token)
    if not session:
        raise HTTPException(401, "登录已过期，请重新登录")
    return {"status": "ok"}


@router.post("/logout")
async def logout(token: str, _: None = Depends(rate_limit_auth)):
    """Logout and invalidate session."""
    await _del_session(token)
    # Best-effort DB delete
    try:
        from db.database import _SessionLocal
        from db.models import Session as SessionModel
        from sqlalchemy import delete
        if _SessionLocal is not None:
            async with _SessionLocal() as db_session:
                await db_session.execute(delete(SessionModel).where(SessionModel.token == token))
                await db_session.commit()
    except Exception as e:
        logger.warning("[auth] logout DB delete failed: %s", e)
    return {"status": "ok"}


@router.get("/me")
async def get_current_user_info(request: Request):
    """Get current user info from token."""
    from api.deps import get_current_user
    session = await get_current_user(request)
    return {
        "user_id": session.get("user_id", ""),
        "auth_type": session.get("auth_type", ""),
        "phone": session.get("phone", ""),
    }


async def validate_token(token: str) -> Optional[dict]:
    """Validate a session token. Returns session data or None.

    Checks Redis first when available (shared / multi-instance state), then
    falls back to the in-memory mirror. Idle TTL (7d) is enforced; on each
    successful validation ``last_active`` is refreshed so active users stay
    logged in. PostgreSQL remains the source of truth across restarts.
    """
    return await _get_session(token)
