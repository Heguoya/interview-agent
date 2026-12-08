"""
MeteredLLMClient — the single gate for ALL LLM calls.

Wraps a real LLM client (which exposes ``async def generate(prompt, system_prompt="")``)
and enforces the billing quota before each call:

    1. decision = await check_quota(user_id, estimated_tokens)
    2. if not allowed -> return None  (caller must downgrade to rule engine)
    3. else result = await self.llm.generate(...)
    4. record_usage(user_id, tokens, model_name)
    5. return result

Sentinel contract
-----------------
On a denied quota the client returns ``None`` (NOT a string). Callers such as
``agent.answer_evaluator.AnswerEvaluator`` must treat ``None`` as "quota
exceeded / free tier, use rule engine". This keeps the gate a clean signal
without exceptions crossing the agent boundary.

If ``user_id`` is ``None`` and ``system`` is not explicitly set, the call is
treated as an untrusted/anonymous call and is DENIED (returns ``None``) rather
than receiving free unlimited LLM. A genuine internal/system caller must pass
``system=True`` to bypass the gate. (All user-facing entry points thread a real
user_id, so they are unaffected by this rule.)
"""

import logging
from typing import Optional

from billing.quota import check_quota, record_usage

logger = logging.getLogger(__name__)


def count_tokens(text: str, model_name: str = "deepseek") -> int:
    """Estimate token count. Uses tiktoken if available, else char/4 fallback.

    tiktoken is imported lazily so a missing dependency never breaks import.
    """
    if not text:
        return 0
    try:
        import tiktoken
        try:
            enc = tiktoken.encoding_for_model(model_name)
        except Exception:
            enc = tiktoken.get_encoding("cl100k_base")
        return len(enc.encode(text))
    except Exception:
        return len(text) // 4


class MeteredLLMClient:
    """Wraps a real LLM client with quota gating + usage metering."""

    # Marker so agents can detect this wrapper and pass user_id through.
    metered = True

    def __init__(self, underlying_llm, model_name: str = "deepseek"):
        self.llm = underlying_llm
        self.model_name = model_name

    async def generate(
        self,
        prompt: str,
        system_prompt: str = "",
        user_id: Optional[str] = None,
        system: bool = False,
    ) -> Optional[str]:
        # Trusted/system call: explicit opt-in via system=True skips the gate.
        # Anonymous (user_id is None) but not explicitly system => deny LLM.
        if user_id is None and not system:
            logger.info("[metered] denied anonymous LLM call (no user_id, system=False)")
            return None
        if user_id is None and system:
            return await self._call_underlying(prompt, system_prompt)

        decision = await check_quota(user_id, estimated_tokens=len(prompt) // 4)
        if not decision.allowed:
            logger.info(
                "[metered] quota denied for user=%s plan=%s reason=%s",
                user_id, decision.plan.id, decision.reason,
            )
            return None  # sentinel: caller downgrades to rule engine

        result = await self._call_underlying(prompt, system_prompt)

        # Meter only successful (non-None) generations.
        tokens = count_tokens(result or "", self.model_name)
        try:
            await record_usage(user_id, tokens, model=self.model_name)
        except Exception as e:
            logger.warning("[metered] record_usage failed: %s", e)

        return result

    async def _call_underlying(self, prompt: str, system_prompt: str) -> str:
        if self.llm is None:
            return ""
        return str(await self.llm.generate(prompt, system_prompt=system_prompt))
