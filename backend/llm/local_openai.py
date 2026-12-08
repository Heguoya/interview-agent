"""
Local OpenAI-compatible LLM client — for local servers without API key auth.

Supports any OpenAI-compatible endpoint (lmstudio, ollama with openai mode, 
local llama-cpp-python server, etc.)

Usage:
    from llm.local_openai import LocalOpenAIClient
    client = LocalOpenAIClient(base_url="http://localhost:11434/v1", model="qwen3.5-4b-instruct")
    response = await client.generate("你的问题")
"""

import asyncio
import json
import logging
import os
from typing import Optional, List, Dict, Any

logger = logging.getLogger(__name__)


class LocalOpenAIClient:
    """Async client for local OpenAI-compatible LLM servers (no API key needed)."""

    def __init__(
        self,
        base_url: str = "http://localhost:8000/v1",
        model: str = "qwen3.5-4b-instruct",
        temperature: float = 0.7,
        max_tokens: int = 2048,
        timeout: int = 120,
    ):
        self.model = model
        self.temperature = temperature
        self.max_tokens = max_tokens
        self._timeout = timeout
        self._base_url = base_url.rstrip("/")

        try:
            from openai import AsyncOpenAI
            self._client = AsyncOpenAI(
                api_key="dummy",  # local server doesn't check
                base_url=self._base_url,
                timeout=timeout,
            )
        except ImportError:
            raise ImportError("openai package is required: pip install openai")

        # Shared executor for sync invoke() — avoids per-call thread explosion
        import concurrent.futures
        self._executor = concurrent.futures.ThreadPoolExecutor(max_workers=4)

    # ── Async interface ──────────────────────────────────────────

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
            logger.error(f"LocalOpenAI generate failed: {e}")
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
            logger.error(f"LocalOpenAI chat failed: {e}")
            return ""

    # ── Sync interface (used by AnswerEvaluator, FollowUp) ───────

    def invoke(self, prompt: str, system_prompt: str = "") -> str:
        """Synchronous wrapper. Uses shared executor."""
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
        """Pure sync call."""
        try:
            from openai import OpenAI
            sync_client = OpenAI(
                api_key="dummy",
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
            logger.error(f"LocalOpenAI sync call failed: {e}")
            return ""

    # ── Helpers ──────────────────────────────────────────────────

    @staticmethod
    def _build_messages(prompt: str, system_prompt: str = "") -> List[Dict]:
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})
        return messages


def create_local_openai_client(config=None) -> LocalOpenAIClient:
    """Factory: create LocalOpenAIClient from Config object or defaults."""
    if config is None:
        from config import config
    return LocalOpenAIClient(
        base_url=getattr(config.model, "local_llm_base_url", os.getenv("LOCAL_LLM_BASE_URL", "http://localhost:11434/v1")),
        model=getattr(config.model, "llm_model", "qwen3.5-4b-instruct"),
        temperature=0.7,
        max_tokens=2048,
    )
