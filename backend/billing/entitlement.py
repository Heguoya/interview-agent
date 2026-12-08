"""
Member entitlements — the single source of truth for plan definitions.

Each downstream agent only reads the capability fields on a :class:`Plan`
(``llm_enabled``, ``quota``, ``features``) and never cares about the underlying
billing model (free / credits / subscription / lifetime). This keeps the
billing framework decoupled from agent logic.
"""

from dataclasses import dataclass, field
from typing import Dict, Optional


# Billing model categories. Mirrors the planning doc §3.3.1.
PlanModel = str  # "free" | "credits" | "subscription" | "lifetime"


@dataclass
class Plan:
    """A single purchasable / default plan.

    Fields required by the task spec: id, name, price_cents, duration_days,
    features, llm_enabled, quota. Plus a few internal helpers (model, credits)
    used by the quota gate.
    """

    id: str                                   # free | credits10 | basic_monthly | pro_monthly | lifetime
    name: str                                 # 中文展示名
    price_cents: int                          # 价格（分）
    duration_days: int                        # 时长（天）；0=无期限，lifetime 用极大值
    features: Dict[str, bool] = field(default_factory=dict)
    llm_enabled: bool = False                 # 是否允许调用 LLM 评估/出题
    quota: Dict[str, Optional[int]] = field(default_factory=dict)  # {"daily_question_limit", "fair_use_daily"}
    # ── internal ──
    model: PlanModel = "free"                 # 计费模型
    credits: int = 0                          # credits 模型可用次数（非 credits 模型为 0）

    def to_dict(self) -> Dict:
        return {
            "id": self.id,
            "name": self.name,
            "price_cents": self.price_cents,
            "duration_days": self.duration_days,
            "features": self.features,
            "llm_enabled": self.llm_enabled,
            "quota": self.quota,
            "model": self.model,
            "credits": self.credits,
        }


# ──────────────────────────────────────────────
# Plan catalog — ~5 plans covering the full funnel
# ──────────────────────────────────────────────
PLAN_CATALOG: Dict[str, Plan] = {
    "free": Plan(
        id="free",
        name="免费版",
        price_cents=0,
        duration_days=0,
        features={
            "follow_up_enabled": False,
            "voice_enabled": False,
            "resume_customization": False,
            "report_export": False,
            "full_score_answer": False,
        },
        llm_enabled=False,
        quota={"daily_question_limit": 3, "fair_use_daily": None},
        model="free",
        credits=0,
    ),
    "credits10": Plan(
        id="credits10",
        name="按次包 · 10次",
        price_cents=990,          # ¥9.9 / 10 次
        duration_days=0,          # 按次不计时长
        features={
            "follow_up_enabled": True,
            "voice_enabled": False,
            "resume_customization": False,
            "report_export": True,
            "full_score_answer": True,
        },
        llm_enabled=True,
        quota={"daily_question_limit": -1, "fair_use_daily": None},
        model="credits",
        credits=10,
    ),
    "basic_monthly": Plan(
        id="basic_monthly",
        name="基础会员 · 月付",
        price_cents=1900,         # ¥19/月
        duration_days=30,
        features={
            "follow_up_enabled": True,
            "voice_enabled": False,
            "resume_customization": False,
            "report_export": True,
            "full_score_answer": True,
        },
        llm_enabled=True,
        quota={"daily_question_limit": 20, "fair_use_daily": None},
        model="subscription",
        credits=0,
    ),
    "pro_monthly": Plan(
        id="pro_monthly",
        name="专业会员 · 月付（最受欢迎）",
        price_cents=3900,         # ¥39/月
        duration_days=30,
        features={
            "follow_up_enabled": True,
            "voice_enabled": True,
            "resume_customization": True,
            "report_export": True,
            "full_score_answer": True,
        },
        llm_enabled=True,
        quota={"daily_question_limit": -1, "fair_use_daily": None},
        model="subscription",
        credits=0,
    ),
    "lifetime": Plan(
        id="lifetime",
        name="终身会员",
        price_cents=99000,        # ¥990 终身
        duration_days=36500,      # ~100 年
        features={
            "follow_up_enabled": True,
            "voice_enabled": True,
            "resume_customization": True,
            "report_export": True,
            "full_score_answer": True,
        },
        llm_enabled=True,
        quota={"daily_question_limit": -1, "fair_use_daily": 50},
        model="lifetime",
        credits=0,
    ),
}
