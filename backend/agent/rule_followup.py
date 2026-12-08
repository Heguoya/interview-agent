"""
Rule-based follow-up generator for the free tier (Phase 3.2).

Extracted from follow_up.py. Provides a pool of generic follow-up templates
used when the candidate was scored by RuleEvaluator (no LLM call). A follow-up
is only returned when the score sits in a middle band: too low means the
candidate is struggling (move on), too high means they already covered it.
"""

import logging
import random
from typing import Optional

logger = logging.getLogger(__name__)

FREE_FOLLOWUP_POOL = [
    "能具体说一说你在项目中遇到这个问题的场景吗？",
    "如果数据量翻 10 倍，你的方案还能撑住吗？",
    "除了你说的方案，还有别的替代做法吗？各有什么取舍？",
    "这个方案有什么潜在风险或边界情况？",
    "如何监控和度量这个方案的效果？",
    "如果让你带一位 junior 工程师落地这个方案，你会先强调哪几点？",
    "在真实生产环境中，这个设计最容易被忽视的坑是什么？",
]


def rule_follow_up(score: float, question: str = "", answer: str = "") -> Optional[str]:
    """Return a rule-based follow-up, or None when one should not be asked.

    *score* in a middle band (40-85) triggers a follow-up; outside the band
    returns None so the caller can fall back to a default prompt or stay silent.
    """
    try:
        score_val = float(score)
    except (TypeError, ValueError):
        return None
    if 40 <= score_val < 85:
        return random.choice(FREE_FOLLOWUP_POOL)
    return None
