"""
DeepSeek API client — OpenAI-compatible chat completions.

Usage:
    from llm.deepseek import DeepSeekClient
    client = DeepSeekClient(api_key="sk-...", model="deepseek-chat")
    response = await client.generate("你的提示")
    response = client.invoke("你的提示")  # sync version
"""

import asyncio
import json
import logging
from typing import Optional, List, Dict, Any

logger = logging.getLogger(__name__)


class DeepSeekClient:
    """Async DeepSeek client compatible with existing agent interfaces.

    Provides both `generate()` (async) and `invoke()` (sync) methods
    so it can be used as a drop-in replacement for the Ollama client.
    """

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.deepseek.com",
        model: str = "deepseek-chat",
        temperature: float = 0.7,
        max_tokens: int = 2048,
        timeout: int = 60,
    ):
        self.model = model
        self.temperature = temperature
        self.max_tokens = max_tokens
        self._timeout = timeout
        self._api_key = api_key
        self._base_url = base_url

        try:
            from openai import AsyncOpenAI
            self._client = AsyncOpenAI(
                api_key=api_key,
                base_url=base_url,
                timeout=timeout,
            )
        except ImportError:
            raise ImportError(
                "openai package is required: pip install openai"
            )

        # Shared executor for sync invoke() — avoids per-call thread explosion
        import concurrent.futures
        self._executor = concurrent.futures.ThreadPoolExecutor(max_workers=4)

    # ── Async interface (used by QuestionGenerator) ──────────────

    async def generate(self, prompt: str, system_prompt: str = "") -> str:
        """Async generation — primary interface for agent modules."""
        messages = self._build_messages(prompt, system_prompt)
        try:
            resp = await self._client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=self.temperature,
                max_tokens=self.max_tokens,
            )
            return resp.choices[0].message.content or ""
        except Exception as e:
            logger.error(f"DeepSeek generate failed: {e}")
            return ""

    async def chat(
        self,
        prompt: str,
        system_prompt: str = "",
        response_format: Optional[Dict] = None,
    ) -> str:
        """Chat with optional JSON response format."""
        messages = self._build_messages(prompt, system_prompt)
        kwargs: Dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
        }
        if response_format:
            kwargs["response_format"] = response_format
        try:
            resp = await self._client.chat.completions.create(**kwargs)
            return resp.choices[0].message.content or ""
        except Exception as e:
            logger.error(f"DeepSeek chat failed: {e}")
            return ""

    # ── Sync interface (used by AnswerEvaluator, FollowUp) ───────

    def invoke(self, prompt: str, system_prompt: str = "") -> str:
        """Synchronous wrapper around generate() for backward compat.

        Uses a shared ThreadPoolExecutor instead of creating a new pool per call.
        """
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                future = self._executor.submit(self._sync_call, prompt, system_prompt)
                return future.result(timeout=self._timeout)
            else:
                return loop.run_until_complete(self.generate(prompt, system_prompt))
        except RuntimeError:
            return self._sync_call(prompt, system_prompt)

    def _sync_call(self, prompt: str, system_prompt: str = "") -> str:
        """Pure sync call using requests as fallback."""
        try:
            from openai import OpenAI
            sync_client = OpenAI(
                api_key=self._api_key,
                base_url=self._base_url,
                timeout=self._timeout,
            )
            messages = self._build_messages(prompt, system_prompt)
            resp = sync_client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=self.temperature,
                max_tokens=self.max_tokens,
            )
            return resp.choices[0].message.content or ""
        except Exception as e:
            logger.error(f"DeepSeek sync call failed: {e}")
            return ""

    # ── Helpers ──────────────────────────────────────────────────

    @staticmethod
    def _build_messages(prompt: str, system_prompt: str = "") -> List[Dict]:
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})
        return messages


def create_deepseek_client(config=None) -> DeepSeekClient:
    """Factory: create DeepSeek client from Config object."""
    if config is None:
        from config import config
    ds = config.deepseek
    if not ds.api_key:
        logger.warning("DEEPSEEK_API_KEY not set — LLM features disabled")
        return None
    return DeepSeekClient(
        api_key=ds.api_key,
        base_url=ds.base_url,
        model=ds.model,
        temperature=ds.temperature,
        max_tokens=ds.max_tokens,
        timeout=ds.timeout,
    )
