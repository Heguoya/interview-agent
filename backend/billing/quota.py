"""
Quota gate — the decision engine behind the billing framework.

``check_quota`` is called *before every LLM call* for a user. It returns a
:class:`QuotaDecision` telling the caller whether the LLM path is allowed or
whether it must downgrade to the (zero-cost) rule engine.

Everything that touches the DB is ``async`` and uses the shared async session
factory from ``db.database`` (matching the Phase 1 async pattern). If no
membership row exists the user is treated as the ``free`` tier.
"""

import logging
from datetime import datetime, date
from db.utils import utcnow
from typing import Optional

from sqlalchemy import select, func, update as sa_update

from .entitlement import PLAN_CATALOG, Plan
from db.models import Membership, UsageLog

logger = logging.getLogger(__name__)


class QuotaDecision:
    """Result of a quota check."""

    def __init__(
        self,
        allowed: bool,
        plan: Plan,
        downgrade: bool = False,
        reason: str = "",
    ):
        self.allowed = allowed        # LLM path permitted?
        self.plan = plan
        self.downgrade = downgrade    # True => caller should use rule engine
        self.reason = reason          # human-readable message for the frontend

    def __repr__(self):
        return f"QuotaDecision(allowed={self.allowed}, downgrade={self.downgrade}, plan={self.plan.id})"


def _session_factory():
    """Return the async session factory, or None if DB is unavailable."""
    from db.database import get_session_local
    return get_session_local()


async def get_effective_plan(user_id: str) -> Plan:
    """Resolve the plan that currently applies to ``user_id``.

    Expired subscriptions automatically fall back to the free tier.
    """
    factory = _session_factory()
    if factory is None:
        return PLAN_CATALOG["free"]

    async with factory() as session:
        membership = (
            await session.execute(select(Membership).where(Membership.user_id == user_id))
        ).scalars().first()

        if membership is None:
            return PLAN_CATALOG["free"]

        # Expired subscription -> free
        if membership.tier == "subscription" and membership.expire_at is not None:
            if membership.expire_at < utcnow():
                return PLAN_CATALOG["free"]

        return PLAN_CATALOG.get(membership.plan_id, PLAN_CATALOG["free"])


async def _count_today(session, user_id: str, resource: str) -> int:
    """Count UsageLog rows for ``user_id`` today of a given resource type."""
    # Use the UTC date to stay consistent with record_usage(), which stores
    # created_at as utcnow(). Mixing local date.today() with UTC
    # storage shifts the daily boundary by the timezone offset and lets the
    # daily cap be exceeded across a local day (e.g. GMT+8).
    today = utcnow().date()
    stmt = (
        select(func.count())
        .select_from(UsageLog)
        .where(
            UsageLog.user_id == user_id,
            UsageLog.model == resource,
            func.date(UsageLog.created_at) == today.isoformat(),
        )
    )
    return int((await session.execute(stmt)).scalar() or 0)


async def check_quota(user_id: str, estimated_tokens: int = 0) -> QuotaDecision:
    """Gate called before every user-facing LLM call.

    Returns a decision. ``allowed=False`` always implies ``downgrade=True``:
    the caller must fall back to the rule engine instead of erroring.
    """
    plan = await get_effective_plan(user_id)

    # Free tier: no LLM at all (zero-cost mandate).
    if not plan.llm_enabled:
        return QuotaDecision(
            False, plan, downgrade=True,
            reason="免费版使用规则评分，升级解锁 AI 深度评估",
        )

    factory = _session_factory()
    if factory is None:
        # Cannot verify paid state -> stay safe on free/rules.
        return QuotaDecision(
            False, plan, downgrade=True,
            reason="会员状态暂时无法校验，已切换规则评分模式",
        )

    async with factory() as session:
        # Row-lock the Membership row before any count reads so concurrent
        # transactions serialize on PostgreSQL. SQLite already serializes all
        # writes globally and does not support SELECT ... FOR UPDATE, so the
        # lock is skipped there. A tiny residual daily-limit race may remain
        # under extremely high concurrency on PG, but is acceptable for MVP.
        membership_stmt = select(Membership).where(Membership.user_id == user_id)
        try:
            bind = session.get_bind()
            dialect_name = bind.dialect.name if bind is not None else "sqlite"
        except Exception:
            dialect_name = "sqlite"
        if dialect_name != "sqlite":
            membership_stmt = membership_stmt.with_for_update()
        membership = (await session.execute(membership_stmt)).scalars().first()

        # Credits model: consume one credit per "question" resource.
        if plan.model == "credits":
            credits_left = membership.credits_left if membership else 0
            if credits_left > 0:
                return QuotaDecision(True, plan)
            return QuotaDecision(
                False, PLAN_CATALOG["free"], downgrade=True,
                reason="次卡已用完，已为你切换免费模式",
            )

        # Subscription / lifetime: daily question cap.
        if plan.quota.get("daily_question_limit", -1) and plan.quota["daily_question_limit"] > 0:
            used = await _count_today(session, user_id, "question")
            if used >= plan.quota["daily_question_limit"]:
                return QuotaDecision(
                    False, plan, downgrade=True,
                    reason=f"今日已达 {plan.quota['daily_question_limit']} 题上限",
                )

        # Lifetime fair-use ceiling.
        fair_use = plan.quota.get("fair_use_daily")
        if fair_use:
            used = await _count_today(session, user_id, "question")
            if used >= fair_use:
                return QuotaDecision(
                    False, plan, downgrade=True,
                    reason="已达公平使用上限，明日重置",
                )

    return QuotaDecision(True, plan)


async def record_usage(user_id: str, actual_tokens: int, model: str = "llm_call") -> None:
    """Persist a usage record and decrement credits where applicable.

    ``model`` doubles as the resource type (``question`` / ``llm_evaluate`` /
    ``llm_call`` / ``voice_*``). Legacy naming kept consistent with the
    ``UsageLog.model`` column.
    """
    factory = _session_factory()
    if factory is None:
        return

    async with factory() as session:
        session.add(UsageLog(
            user_id=user_id,
            interview_id="",
            tokens=actual_tokens,
            model=model,
            created_at=utcnow(),
        ))

        # Decrement credits on question consumption.
        # Atomic: UPDATE ... WHERE credits_left > 0 + rowcount check, so
        # concurrent requests cannot over-run the credit balance (TOCTOU fix).
        if model == "question":
            stmt = sa_update(Membership).where(
                Membership.user_id == user_id,
                Membership.tier == "credits",
                Membership.credits_left > 0,
            ).values(credits_left=Membership.credits_left - 1)
            res = await session.execute(stmt)
            if res.rowcount == 0:
                logger.warning(
                    "[quota] credits not decremented for user=%s "
                    "(concurrent exhaustion or non-credits plan)", user_id
                )

        await session.commit()
