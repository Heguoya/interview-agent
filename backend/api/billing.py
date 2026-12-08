"""
Billing API — plan catalog, order creation, WeChat Pay callback, and entitlement.

Two modes coexist:
  * Real WeChat Pay V3 (JSAPI) when merchant credentials are configured
    (config.wxpay.enabled). create_order returns front-end pay params; the
    /wxpay/notify callback verifies + decrypts, then grants entitlement.
  * Mock mode (default / no credentials): create_order returns a placeholder;
    /activate grants via TEST_ACTIVATION_CODE. Lets the full paid flow be
    exercised end-to-end in dev without a merchant account.

All state-changing endpoints require authentication (get_current_user).

  GET  /api/billing/plans        -> plan catalog (public)
  GET  /api/billing/me           -> caller's current entitlement
  POST /api/billing/create_order -> create order (real pay params or mock)
  POST /api/billing/activate     -> test-mode activation via TEST_ACTIVATION_CODE
  GET  /api/billing/orders/{id}  -> order status (for client polling)
  POST /api/billing/wxpay/notify -> WeChat Pay success callback (no auth)
"""

import logging
import os
import json
from datetime import datetime, timedelta
from db.utils import utcnow
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from api.deps import get_current_user
from config import config
from db.database import get_db
from sqlalchemy import select
from db.models import Membership, Order
from billing.entitlement import PLAN_CATALOG
from billing.wx_pay import WeChatPayV3, WeChatPayError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/billing", tags=["billing"])

# Lazily-built WeChat Pay client (None when not enabled or not yet built).
_wxpay_client: Optional[WeChatPayV3] = None


def _get_wxpay_client() -> Optional[WeChatPayV3]:
    global _wxpay_client
    if _wxpay_client is None and config.wxpay.enabled:
        _wxpay_client = WeChatPayV3(
            mchid=config.wxpay.mchid,
            appid=config.wxpay.appid,
            api_v3_key=config.wxpay.api_v3_key,
            serial_no=config.wxpay.serial_no,
            private_key_pem=config.wxpay.private_key,
            notify_url=config.wxpay.notify_url,
        )
    return _wxpay_client


# ──────────────────────────────────────────────
# Request models
# ──────────────────────────────────────────────
class CreateOrderRequest(BaseModel):
    plan_id: str


class ActivateRequest(BaseModel):
    code: str
    plan_id: str = "pro_monthly"   # which tier to activate


# ──────────────────────────────────────────────
# Entitlement grant (shared by activate + callback)
# ──────────────────────────────────────────────
async def grant_membership(db, user_id: str, plan) -> Membership:
    """按 plan 模型发放/续期/叠加权益，写入 Membership 表。

    - credits:     叠加 credits_left
    - subscription: 从现有到期时间(若未过期)或现在起顺延 duration_days 天
    - lifetime:     顺延 duration_days 天(规划里为 36500)
    - free:         credits 清零、到期置空
    """
    now = utcnow()
    existing = (
        await db.execute(select(Membership).where(Membership.user_id == user_id))
    ).scalars().first()
    if existing is None:
        existing = Membership(user_id=user_id)
        existing.created_at = now
        db.add(existing)

    existing.plan_id = plan.id
    existing.tier = plan.model

    if plan.model == "credits":
        existing.credits_left = (existing.credits_left or 0) + plan.credits
    elif plan.model in ("subscription", "lifetime"):
        base = existing.expire_at if (existing.expire_at and existing.expire_at > now) else now
        days = plan.duration_days if plan.duration_days and plan.duration_days > 0 else 36500
        existing.expire_at = base + timedelta(days=days)
        existing.credits_left = existing.credits_left or 0
    else:  # free
        existing.credits_left = 0
        existing.expire_at = None

    await db.flush()
    return existing


# ──────────────────────────────────────────────
# Endpoints
# ──────────────────────────────────────────────
@router.get("/plans")
async def get_plans():
    """Public: return the full plan catalog."""
    from billing.entitlement import PLAN_CATALOG as catalog
    return [p.to_dict() for p in catalog.values()]


@router.get("/me")
async def get_my_membership(
    user: dict = Depends(get_current_user),
    db=Depends(get_db),
):
    """Return the authenticated user's current entitlement.

    No Membership row => free defaults. An expired subscription/lifetime row
    is downgraded to free so the gate can't serve stale paid capability.
    """
    user_id = user["user_id"]
    row = (
        await db.execute(select(Membership).where(Membership.user_id == user_id))
    ).scalars().first()

    plan = PLAN_CATALOG.get(row.plan_id if row else "free") or PLAN_CATALOG["free"]
    expire_at: Optional[datetime] = row.expire_at if row else None

    # Expiry downgrade: paid plan whose expire_at is in the past => free.
    if expire_at is not None and expire_at < utcnow():
        plan = PLAN_CATALOG["free"]
        expire_at = None

    is_paid = plan.model != "free"
    return {
        "user_id": user_id,
        "plan_id": plan.id,
        "tier": plan.model,
        "is_paid": is_paid,
        "plan_name": plan.name,
        "credits_left": row.credits_left if row else 0,
        "expire_at": expire_at.isoformat() if expire_at else None,
        "daily_question_limit": plan.quota.get("daily_question_limit"),
        "features": plan.features,
        "llm_enabled": plan.llm_enabled,
    }


@router.post("/create_order")
async def create_order(
    req: CreateOrderRequest,
    request: Request,
    user: dict = Depends(get_current_user),
    db=Depends(get_db),
):
    """Create an order for the authenticated user + chosen plan.

    Real WeChat Pay (JSAPI) when credentials are configured — returns front-end
    pay params (paySign etc.). Otherwise returns a mock placeholder so the paid
    flow can still be exercised via /activate in dev.
    """
    plan = PLAN_CATALOG.get(req.plan_id)
    if plan is None:
        raise HTTPException(400, f"未知套餐: {req.plan_id}")

    order = Order(
        user_id=user["user_id"],
        plan_id=plan.id,
        amount_cents=plan.price_cents,
        status="pending",
    )
    db.add(order)
    await db.flush()  # populate order.id for out_trade_no

    out_trade_no = f"IV{order.id:010d}"

    client = _get_wxpay_client()
    if client is not None:
        openid = user.get("openid") or user["user_id"]
        try:
            pay = client.create_jsapi_order(
                out_trade_no, plan.name, plan.price_cents, openid
            )
        except WeChatPayError as e:
            logger.error("wx create_order failed: %s", e)
            raise HTTPException(502, f"微信支付下单失败: {e}")
        return {
            "order_id": order.id,
            "out_trade_no": out_trade_no,
            "plan_id": plan.id,
            "amount_cents": plan.price_cents,
            "status": "pending",
            "pay": pay,
        }

    # Mock mode (no merchant credentials).
    return {
        "order_id": order.id,
        "out_trade_no": out_trade_no,
        "plan_id": plan.id,
        "amount_cents": plan.price_cents,
        "status": "pending",
        "mock_payment": {
            "provider": "wechat_pay",
            "note": "未配置微信支付商户号，当前为占位 mock 支付凭证；配置后返回真实 JSAPI 调起参数",
            "pay_url": f"mock://pay/{order.id}",
        },
    }


@router.get("/orders/{order_id}")
async def get_order(
    order_id: int,
    user: dict = Depends(get_current_user),
    db=Depends(get_db),
):
    """Order status lookup (for client polling). Scoped to the caller."""
    order = (
        await db.execute(
            select(Order).where(Order.id == order_id, Order.user_id == user["user_id"])
        )
    ).scalars().first()
    if not order:
        raise HTTPException(404, "订单不存在")
    return {
        "order_id": order.id,
        "plan_id": order.plan_id,
        "amount_cents": order.amount_cents,
        "status": order.status,
        "wx_trade_no": order.wx_trade_no,
        "paid_at": order.paid_at.isoformat() if order.paid_at else None,
    }


@router.post("/wxpay/notify")
async def wxpay_notify(request: Request, db=Depends(get_db)):
    """WeChat Pay success callback.

    Verifies the signature (+decrypts the resource when platform cert is
    configured), then grants entitlement via process_paid_notification.
    Returns the required {code:"SUCCESS"} envelope so WeChat stops retrying.
    """
    raw = await request.body()
    body_str = raw.decode("utf-8")
    wxpay = config.wxpay

    if wxpay.enabled and wxpay.platform_public_key:
        if not WeChatPayV3.verify_signature(
            wxpay.platform_public_key,
            request.headers.get("Wechatpay-Timestamp", ""),
            request.headers.get("Wechatpay-Nonce", ""),
            body_str,
            request.headers.get("Wechatpay-Signature", ""),
        ):
            raise HTTPException(401, "invalid signature")
        try:
            resource = json.loads(body_str)["resource"]
            data = WeChatPayV3.decrypt_resource(wxpay.api_v3_key, resource)
        except Exception as e:
            logger.error("wx notify decrypt failed: %s", e)
            raise HTTPException(400, "bad resource")
    else:
        # Dev / no-cert path: body is already the decrypted transaction JSON.
        data = json.loads(body_str)

    out_trade_no = data.get("out_trade_no")
    transaction_id = data.get("transaction_id", "")
    trade_state = data.get("trade_state", "SUCCESS")

    result = await process_paid_notification(db, out_trade_no, transaction_id, trade_state)
    if result.get("error"):
        # Idempotent: still ack SUCCESS to stop retries for non-retryable errors.
        pass
    return {"code": "SUCCESS", "message": "成功"}


async def process_paid_notification(
    db, out_trade_no: str, transaction_id: str, trade_state: str = "SUCCESS"
) -> dict:
    """Grant entitlement after a verified/decrypted success notification.

    out_trade_no format: "IV{order.id:010d}" (see create_order).
    """
    if trade_state != "SUCCESS":
        return {"ok": False, "ignored": True, "trade_state": trade_state}
    if not out_trade_no or not out_trade_no.startswith("IV"):
        return {"ok": False, "error": "bad out_trade_no"}

    try:
        order_id = int(out_trade_no[2:])
    except ValueError:
        return {"ok": False, "error": "bad out_trade_no"}

    order = (
        await db.execute(select(Order).where(Order.id == order_id))
    ).scalars().first()
    if not order:
        return {"ok": False, "error": "order not found"}

    if order.status == "paid":
        return {"ok": True, "already_paid": True}

    order.status = "paid"
    order.wx_trade_no = transaction_id
    order.paid_at = utcnow()

    plan = PLAN_CATALOG.get(order.plan_id)
    if plan is None:
        return {"ok": False, "error": f"unknown plan {order.plan_id}"}

    await grant_membership(db, order.user_id, plan)
    await db.flush()
    return {"ok": True, "user_id": order.user_id, "plan_id": plan.id}


@router.post("/activate")
async def activate_membership(
    req: ActivateRequest,
    request: Request,
    user: dict = Depends(get_current_user),
    db=Depends(get_db),
):
    """Manual / test-mode activation bridge (dev).

    Validates ``TEST_ACTIVATION_CODE`` (env). On success, grants the chosen
    plan via the shared grant_membership() so behavior matches the real
    payment path. This is the only way to grant paid access without WeChat Pay.
    """
    expected_code = os.getenv("TEST_ACTIVATION_CODE", "")
    if not expected_code or req.code != expected_code:
        raise HTTPException(403, "激活码无效")

    plan = PLAN_CATALOG.get(req.plan_id)
    if plan is None:
        raise HTTPException(400, f"未知套餐: {req.plan_id}")

    user_id = user["user_id"]
    await grant_membership(db, user_id, plan)
    expire_at = (
        await db.execute(select(Membership).where(Membership.user_id == user_id))
    ).scalars().first()
    expire_at = expire_at.expire_at if expire_at else None

    return {
        "ok": True,
        "user_id": user_id,
        "plan_id": plan.id,
        "tier": plan.model,
        "expire_at": expire_at.isoformat() if expire_at else None,
        "message": "已激活（测试模式）。真实支付将在微信支付商户号配置后自动发放。",
    }
