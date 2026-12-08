"""
Follow-up Generator: generates targeted follow-up questions using DeepSeek.
"""

import logging
from typing import Optional

from agent.rule_followup import rule_follow_up as _rule_follow_up_fn

logger = logging.getLogger(__name__)

FOLLOWUP_SYSTEM_PROMPT = (
    "你是一位温和但有深度的技术面试官。"
    "当候选人回答不够完整时，你会用引导性的追问帮助他们展示更多能力。"
    "追问要自然、有引导性，像真人面试官一样。"
    "输出使用简体中文，语气自然、像真人面试官，避免生硬书面腔；表达简洁到位，不堆砌套话。"
    "技术专名（如 Redis、JVM、GC、MySQL、Kafka、Docker、Kubernetes、gRPC 等）一律保留英文原文，不要音译或翻译。"
)


class FollowUpGenerator:
    def __init__(self, llm_client=None):
        self.llm = llm_client

    async def should_follow_up(self, evaluation: dict) -> bool:
        score = evaluation.get("total_score", 0)
        if score < 60:
            return False  # too low, move on
        if score < 80:
            return True   # can improve with follow-up
        if evaluation.get("missing_points"):
            return True
        return False

    async def generate(self, question: str, answer: str, evaluation: dict,
                       user_id: Optional[str] = None) -> str:
        missing = evaluation.get("missing_points", [])
        if self.llm:
            return await self._llm_follow_up(question, answer, evaluation, missing, user_id=user_id)
        return self._rule_follow_up(evaluation)

    async def _llm_follow_up(self, question: str, answer: str,
                              evaluation: dict, missing: list,
                              user_id: Optional[str] = None) -> str:
        missing_str = ", ".join(missing) if missing else "未覆盖的深层原理"
        prompt = (
            f"原面试题：{question}\n"
            f"候选人回答摘要：{answer[:200]}\n"
            f"得分：{evaluation.get('total_score')}/100\n"
            f"遗漏知识点：{missing_str}\n\n"
            "请以面试官口吻生成一个追问，引导候选人补充遗漏的知识点。"
            "追问要自然、有引导性，不要重复原问题。只返回追问内容，不要其他文字。"
        )
        try:
            if getattr(self.llm, "metered", False):
                resp = await self.llm.generate(prompt, system_prompt=FOLLOWUP_SYSTEM_PROMPT, user_id=user_id)
                if resp is None:  # quota denied -> rule fallback
                    return self._rule_follow_up(evaluation)
                return str(resp)
            if hasattr(self.llm, 'invoke'):
                return str(self.llm.invoke(prompt, system_prompt=FOLLOWUP_SYSTEM_PROMPT))
            elif hasattr(self.llm, 'generate'):
                return str(await self.llm.generate(prompt, system_prompt=FOLLOWUP_SYSTEM_PROMPT))
            elif callable(self.llm):
                return str(self.llm(prompt))
        except Exception as e:
            logger.warning(f"Follow-up LLM failed: {e}")
        return self._rule_follow_up(evaluation)

    def _rule_follow_up(self, evaluation: dict) -> str:
        score = evaluation.get("total_score", 0)
        question = evaluation.get("question", "")
        result = _rule_follow_up_fn(score, question, "")
        if result:
            return result
        # Fallback (e.g. score out of band) — keep a useful, non-empty prompt.
        return "你能补充一下这个机制在极端场景下的表现吗？比如高并发或大数据量时会出现什么问题？"
