"""
Billing / quota unit tests.

Covers three layers of the billing framework:
  1. entitlement.py  — pure plan-catalog logic (no DB)
  2. quota.py         — QuotaDecision, get_effective_plan, check_quota, record_usage
  3. llm.metered_client.MeteredLLMClient — the single gate in front of every LLM call

The DB layer is exercised against a throwaway SQLite file (no PostgreSQL / Redis
required), so these tests run fully offline and fast. To keep SQLite DDL clean
we block ``pgvector`` import at the very top so ``KnowledgeEmbedding.embedding``
falls back to the ``Text`` column type.
"""

import sys

# Block pgvector import BEFORE any project module is imported. db.models guards
# the import in try/except, so this makes _HAS_PGVECTOR=False -> Text fallback.
sys.modules["pgvector"] = None

import os
import asyncio
from datetime import datetime, timedelta
from db.utils import utcnow

# Make the backend importable when pytest is launched from anywhere.
_BACKEND_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _BACKEND_ROOT not in sys.path:
    sys.path.insert(0, _BACKEND_ROOT)

import pytest
from sqlalchemy import delete

from db.database import init_db, close_db, get_session_local
from db.models import Membership, UsageLog
from billing.entitlement import PLAN_CATALOG, Plan
from billing.quota import (
    QuotaDecision,
    check_quota,
    record_usage,
    get_effective_plan,
)
from llm.metered_client import MeteredLLMClient, count_tokens


# ─────────────────────────────────────────────────────────────
# Fixtures
# ─────────────────────────────────────────────────────────────

_DB_FILE = "./_tmp_test_billing.db"


@pytest.fixture(scope="session")
async def _billing_db():
    """Initialize a throwaway SQLite DB for the whole billing test session."""
    if os.path.exists(_DB_FILE):
        os.remove(_DB_FILE)
    await init_db(f"sqlite+aiosqlite:///{_DB_FILE}")
    yield
    await close_db()
    if os.path.exists(_DB_FILE):
        os.remove(_DB_FILE)


@pytest.fixture(autouse=True)
async def _clean_billing(_billing_db):
    """Truncate billing tables before each test for isolation."""
    yield
    factory = get_session_local()
    if factory is None:
        return
    async with factory() as s:
        await s.execute(delete(Membership))
        await s.execute(delete(UsageLog))
        await s.commit()


# ─────────────────────────────────────────────────────────────
# Seed helpers
# ─────────────────────────────────────────────────────────────

async def _seed_membership(
    user_id: str,
    plan_id: str,
    tier: str,
    credits_left: int = 0,
    expire_at=None,
):
    factory = get_session_local()
    async with factory() as s:
        s.add(
            Membership(
                user_id=user_id,
                plan_id=plan_id,
                tier=tier,
                credits_left=credits_left,
                expire_at=expire_at,
            )
        )
        await s.commit()


async def _seed_usage_today(user_id: str, count: int, model: str = "question"):
    factory = get_session_local()
    now = utcnow()
    async with factory() as s:
        for _ in range(count):
            s.add(
                UsageLog(
                    user_id=user_id,
                    interview_id="seed",
                    tokens=10,
                    model=model,
                    created_at=now,
                )
            )
        await s.commit()


# ─────────────────────────────────────────────────────────────
# 1) entitlement.py — pure logic
# ─────────────────────────────────────────────────────────────


def test_plan_catalog_shape():
    assert "free" in PLAN_CATALOG
    for pid, plan in PLAN_CATALOG.items():
        assert isinstance(plan, Plan)
        assert plan.id == pid
        assert plan.price_cents >= 0
        assert isinstance(plan.quota, dict)


def test_free_plan_has_no_llm():
    free = PLAN_CATALOG["free"]
    assert free.llm_enabled is False
    assert free.model == "free"


def test_paid_plans_enable_llm():
    for pid in ("credits10", "basic_monthly", "pro_monthly", "lifetime"):
        assert PLAN_CATALOG[pid].llm_enabled is True, pid


def test_credits_plan_model_and_balance():
    c = PLAN_CATALOG["credits10"]
    assert c.model == "credits"
    assert c.credits == 10
    assert c.quota["daily_question_limit"] == -1


def test_subscription_daily_limit_present():
    assert PLAN_CATALOG["basic_monthly"].quota["daily_question_limit"] == 20
    assert PLAN_CATALOG["pro_monthly"].quota["daily_question_limit"] == -1


def test_lifetime_fair_use_ceiling():
    assert PLAN_CATALOG["lifetime"].quota["fair_use_daily"] == 50
    assert PLAN_CATALOG["lifetime"].duration_days == 36500


def test_plan_to_dict_keys():
    d = PLAN_CATALOG["pro_monthly"].to_dict()
    for k in ("id", "name", "price_cents", "duration_days", "features",
              "llm_enabled", "quota", "model", "credits"):
        assert k in d


# ─────────────────────────────────────────────────────────────
# 2) quota.py — DB-backed decision engine
# ─────────────────────────────────────────────────────────────


async def test_effective_plan_free_when_no_membership():
    plan = await get_effective_plan("ghost_user")
    assert plan.id == "free"
    assert plan.llm_enabled is False


async def test_effective_plan_resolves_paid():
    await _seed_membership("u_basic", "basic_monthly", "subscription")
    plan = await get_effective_plan("u_basic")
    assert plan.id == "basic_monthly"
    assert plan.llm_enabled is True


async def test_effective_plan_expired_subscription_falls_to_free():
    await _seed_membership(
        "u_exp",
        "basic_monthly",
        "subscription",
        expire_at=utcnow() - timedelta(days=1),
    )
    plan = await get_effective_plan("u_exp")
    assert plan.id == "free"


async def test_effective_plan_active_subscription_kept():
    await _seed_membership(
        "u_act",
        "basic_monthly",
        "subscription",
        expire_at=utcnow() + timedelta(days=30),
    )
    plan = await get_effective_plan("u_act")
    assert plan.id == "basic_monthly"


async def test_check_quota_free_denies_with_downgrade():
    dec = await check_quota("free_only_user")
    assert dec.allowed is False
    assert dec.downgrade is True
    assert dec.plan.id == "free"


async def test_check_quota_credits_has_balance_allowed():
    await _seed_membership("u_cred", "credits10", "credits", credits_left=3)
    dec = await check_quota("u_cred")
    assert dec.allowed is True
    assert dec.downgrade is False
    assert dec.plan.id == "credits10"


async def test_check_quota_credits_exhausted_downgrade():
    await _seed_membership("u_cred0", "credits10", "credits", credits_left=0)
    dec = await check_quota("u_cred0")
    assert dec.allowed is False
    assert dec.downgrade is True
    # Exhausted credits drop the user to the free tier experience.
    assert dec.plan.id == "free"


async def test_check_quota_subscription_daily_limit_enforced():
    await _seed_membership("u_daily", "basic_monthly", "subscription")
    # basic_monthly daily limit = 20
    await _seed_usage_today("u_daily", 20)
    dec = await check_quota("u_daily")
    assert dec.allowed is False
    assert dec.downgrade is True
    assert "20" in dec.reason


async def test_check_quota_subscription_under_limit_allowed():
    await _seed_membership("u_daily2", "basic_monthly", "subscription")
    await _seed_usage_today("u_daily2", 19)  # limit 20 -> still allowed
    dec = await check_quota("u_daily2")
    assert dec.allowed is True


async def test_check_quota_lifetime_fair_use_enforced():
    await _seed_membership("u_life", "lifetime", "lifetime")
    # lifetime fair_use_daily = 50, daily_question_limit = -1
    await _seed_usage_today("u_life", 50)
    dec = await check_quota("u_life")
    assert dec.allowed is False
    assert dec.downgrade is True


async def test_check_quota_lifetime_under_fair_use_allowed():
    await _seed_membership("u_life2", "lifetime", "lifetime")
    await _seed_usage_today("u_life2", 49)
    dec = await check_quota("u_life2")
    assert dec.allowed is True


async def test_record_usage_logs_and_decrements_credits():
    await _seed_membership("u_rec", "credits10", "credits", credits_left=5)
    await record_usage("u_rec", 120, model="question")

    factory = get_session_local()
    async with factory() as s:
        from sqlalchemy import select
        mem = (await s.execute(
            select(Membership).where(Membership.user_id == "u_rec")
        )).scalars().first()
        logs = (await s.execute(
            select(UsageLog).where(UsageLog.user_id == "u_rec")
        )).scalars().all()

    assert mem.credits_left == 4
    assert len(logs) == 1
    assert logs[0].tokens == 120
    assert logs[0].model == "question"


async def test_record_usage_non_question_does_not_decrement():
    await _seed_membership("u_rec2", "credits10", "credits", credits_left=5)
    await record_usage("u_rec2", 50, model="llm_evaluate")
    factory = get_session_local()
    async with factory() as s:
        from sqlalchemy import select
        mem = (await s.execute(
            select(Membership).where(Membership.user_id == "u_rec2")
        )).scalars().first()
    assert mem.credits_left == 5  # only "question" consumes a credit


async def test_record_usage_no_factory_is_safe():
    # Force the session factory to None to simulate DB-down; must not raise.
    import db.database as dbmod
    saved = dbmod._SessionLocal
    dbmod._SessionLocal = None
    try:
        await record_usage("u_nodb", 10, model="question")
    finally:
        dbmod._SessionLocal = saved


# ─────────────────────────────────────────────────────────────
# 3) MeteredLLMClient — the LLM gate
# ─────────────────────────────────────────────────────────────


class _MockLLM:
    def __init__(self):
        self.calls = []

    async def generate(self, prompt: str, system_prompt: str = "") -> str:
        self.calls.append(prompt)
        return "LLM_REPLY"


def test_count_tokens_fallback():
    assert count_tokens("") == 0
    assert count_tokens("你好世界") > 0


async def test_metered_anonymous_denied():
    llm = _MockLLM()
    client = MeteredLLMClient(llm)
    result = await client.generate("prompt", user_id=None)
    assert result is None
    assert llm.calls == []  # anonymous never reaches the model


async def test_metered_system_bypass_runs_llm():
    llm = _MockLLM()
    client = MeteredLLMClient(llm)
    result = await client.generate("prompt", user_id=None, system=True)
    assert result == "LLM_REPLY"
    assert len(llm.calls) == 1


async def test_metered_free_user_downgrades_to_none():
    llm = _MockLLM()
    client = MeteredLLMClient(llm)
    result = await client.generate("prompt", user_id="free_only_user")
    assert result is None
    assert llm.calls == []  # gate blocks before any LLM spend


async def test_metered_paid_user_runs_and_meters():
    await _seed_membership("u_paid", "credits10", "credits", credits_left=2)
    llm = _MockLLM()
    client = MeteredLLMClient(llm)
    result = await client.generate("prompt text", user_id="u_paid")
    assert result == "LLM_REPLY"
    assert len(llm.calls) == 1

    # credit should have been decremented by the "question" metering? No —
    # generate() records usage with model=self.model_name ("deepseek"), not
    # "question", so credits are untouched here; only the usage log is written.
    factory = get_session_local()
    async with factory() as s:
        from sqlalchemy import select
        mem = (await s.execute(
            select(Membership).where(Membership.user_id == "u_paid")
        )).scalars().first()
        logs = (await s.execute(
            select(UsageLog).where(UsageLog.user_id == "u_paid")
        )).scalars().all()
    assert mem.credits_left == 2  # not decremented by a plain LLM generate
    assert len(logs) == 1
    assert logs[0].model == "deepseek"


async def test_metered_paid_user_without_balance_downgrades():
    await _seed_membership("u_paid0", "credits10", "credits", credits_left=0)
    llm = _MockLLM()
    client = MeteredLLMClient(llm)
    result = await client.generate("prompt", user_id="u_paid0")
    assert result is None
    assert llm.calls == []
