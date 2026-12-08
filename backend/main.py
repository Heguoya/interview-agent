"""
Interview Agent Platform v4 — Unified Backend
FastAPI + RAG + WebSocket + Voice

Usage:
    python main.py                    # Start with defaults (port 8000)
    python main.py --port 9000        # Custom port
    python main.py --reload           # Dev mode with auto-reload
"""

import asyncio
import sys
import os
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from config import config, Config
from logging_config import setup_logging

logger = logging.getLogger(__name__)

# Dev mode flag (mirrors api.deps.DEV_MODE) for CORS safety warnings.
_DEV_MODE = os.getenv("DEV_MODE", "false").lower() == "true"

# ──────────────────────────────────────────────
# Application Lifespan
# ──────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup / shutdown lifecycle with per-component error isolation."""
    setup_logging()
    logger.info("=" * 60)
    logger.info("  Interview Agent Platform v4 starting up")
    logger.info("=" * 60)

    services = {}
    app.state.init_errors = {}
    app.state.pending = set()      # components still initializing in background
    app.state.services = services

    # ── Database (mandatory) ──
    try:
        from db.database import init_db, close_db
        await init_db()
        services["db"] = True
        logger.info("[init] Database: OK")
    except Exception as e:
        app.state.init_errors["db"] = str(e)
        logger.error("[init] Database FAILED: %s", e, exc_info=True)

    # ── Redis (optional, graceful fallback) ──
    # Initialized BEFORE the auth session cache so sessions warm into Redis.
    redis_client = None
    try:
        import redis.asyncio as aioredis
        redis_client = aioredis.from_url(os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0"))
        await redis_client.ping()
        services["redis"] = redis_client
        logger.info("[init] Redis: OK")
    except Exception as e:
        app.state.init_errors["redis"] = str(e)
        logger.error("[init] Redis FAILED (auth sessions fall back to in-memory): %s", e)

    # ── Load auth session cache from DB into Redis + in-memory ──
    try:
        from api.auth import _load_sessions_cache, set_redis_client
        set_redis_client(redis_client)   # None when Redis unavailable -> fallback
        await _load_sessions_cache()
        logger.info("[init] Auth sessions loaded from DB")
    except Exception as e:
        logger.warning("[init] Session cache load failed: %s", e)

    # ── Observability ──
    obs = None
    try:
        from observability import get_observability
        obs = get_observability("./data/eval_traces.db")
        services["obs"] = True
        logger.info("[init] Observability: enabled")
    except Exception as e:
        app.state.init_errors["obs"] = str(e)
        logger.warning("[init] Observability unavailable: %s", e)

    # ── RAG pipeline + orchestrator (heavy ML load) is initialized in the
    # background (see _init_rag_and_orchestrator, launched near the end of
    # lifespan) so the server becomes reachable within ~1s.

    # ── LLM client ──
    llm = None
    try:
        if config.model.llm_provider == "deepseek" and config.deepseek.api_key:
            from llm.deepseek import DeepSeekClient
            llm = DeepSeekClient(
                api_key=config.deepseek.api_key,
                base_url=config.deepseek.base_url,
                model=config.deepseek.model,
                temperature=config.deepseek.temperature,
                max_tokens=config.deepseek.max_tokens,
            )
            logger.info("[init] LLM: DeepSeek %s", config.deepseek.model)
        elif config.model.llm_provider == "local":
            from llm.local_openai import LocalOpenAIClient
            llm = LocalOpenAIClient(
                base_url=config.model.local_llm_base_url,
                model=config.model.llm_model,
            )
            logger.info("[init] LLM: Local OpenAI %s @ %s", config.model.llm_model, config.model.local_llm_base_url)
        elif config.model.llm_provider == "ollama":
            import ollama
            ollama.Client(host=config.model.ollama_host)
            llm = _OllamaLLM(model=config.model.llm_model, host=config.model.ollama_host)
            logger.info("[init] LLM: Ollama %s", config.model.llm_model)
        if llm:
            services["llm"] = True
    except Exception as e:
        app.state.init_errors["llm"] = str(e)
        logger.warning("[init] LLM unavailable, will use rule-based fallback: %s", e)

    # ── Metered LLM client (billing gate) ──
    # Wrap the real client so every user-facing LLM call is quota-checked and
    # metered. user_id is threaded by the agents at call time (see 2.7).
    metered_llm = None
    try:
        from llm.metered_client import MeteredLLMClient
        if llm is not None:
            _model_name = (
                config.deepseek.model
                if config.model.llm_provider == "deepseek"
                else config.model.llm_model
            )
            metered_llm = MeteredLLMClient(llm, model_name=_model_name)
            logger.info("[init] MeteredLLMClient: OK (gate active)")
    except Exception as e:
        logger.warning("[init] MeteredLLMClient setup failed, falling back to raw llm: %s", e)
        metered_llm = llm

    # Expose the metered client so voice/text endpoints can request a
    # quota-gated LLM pass (e.g. ASR contextual correction). Not exposed in
    # /health (would leak client internals) — only used internally.
    if metered_llm is not None:
        services["llm_client"] = metered_llm

    # ── Agent orchestrator is built in the background task below ──

    logger.info("[init] TTS provider: %s", config.tts.provider)

    # ── Heavy ML models (embedder + Whisper) load in the background so the
    # server is ready to serve within ~1s. RAG / interview endpoints come
    # online a few seconds later; /health reports them under "starting".
    app.state.pending.add("rag")
    app.state.pending.add("orchestrator")
    asyncio.create_task(
        _init_rag_and_orchestrator(app, services, metered_llm, llm, obs, redis_client)
    )
    asyncio.create_task(_warmup_whisper())

    logger.info("=" * 60)
    if app.state.pending:
        logger.info("[init] Fast components healthy; background still loading: %s",
                    sorted(app.state.pending))
    elif app.state.init_errors:
        logger.warning("[init] Completed with errors in: %s", list(app.state.init_errors.keys()))
    else:
        logger.info("[init] All components healthy")
    yield

    # ── Shutdown ──
    logger.info("[shutdown] Interview Agent stopping...")
    try:
        from db.database import close_db
        await close_db()
    except Exception as e:
        logger.warning("[shutdown] DB close error: %s", e)
    logger.info("[shutdown] Done.")


async def _init_rag_and_orchestrator(app, services, metered_llm, llm, obs, redis_client):
    """Build embedder + vector store + retriever + interview orchestrator.

    Runs as a background task so startup is not blocked on the ~20s embedding
    model load. Updates ``app.state.services`` on success and clears the
    pending flag; on failure records ``init_errors`` so /health degrades.
    """
    try:
        from rag.embedder import get_embedder
        from rag.vector_store import create_vector_store
        from rag.retriever import Retriever

        logger.info("[init] Loading embedder...")
        embedder = get_embedder(
            model_name=config.model.embedding_model,
            device=config.model.embedding_device,
        )
        logger.info("[init] Connecting vector store...")
        vector_store = create_vector_store(
            backend=config.vector_store.backend,
            persist_dir=config.vector_store.persist_dir,
            embedding_dim=embedder.dimension,
            redis_url=config.vector_store.redis_url,
            db_url=config.app.db_path,
        )
        retriever = Retriever(
            vector_store=vector_store,
            embedder=embedder,
            use_reranker=config.rag.use_reranker,
            obs=obs,
        )
        services["retriever"] = retriever
        app.state.pending.discard("rag")
        logger.info("[init] RAG: OK (backend=%s, dim=%d)",
                    config.vector_store.backend, embedder.dimension)

        from agent.question_generator import QuestionGenerator
        from agent.answer_evaluator import AnswerEvaluator
        from agent.follow_up import FollowUpGenerator
        from agent.summarizer import Summarizer
        from agent.orchestrator import InterviewOrchestrator

        question_gen = QuestionGenerator(retriever=retriever, llm_client=metered_llm)

        # ── RuleEvaluator (free-tier degradation engine) ──
        rule_evaluator = None
        try:
            from agent.rule_evaluator import RuleEvaluator
            rule_evaluator = RuleEvaluator()
            logger.info("[init] RuleEvaluator: OK (free-tier degradation live)")
        except Exception as e:
            logger.warning("[init] RuleEvaluator setup failed: %s", e)

        evaluator = AnswerEvaluator(
            retriever=retriever, llm_client=metered_llm, obs=obs,
            rule_evaluator=rule_evaluator,
        )
        follow_up = FollowUpGenerator(llm_client=metered_llm)
        summarizer = Summarizer(llm_client=metered_llm)

        orchestrator = InterviewOrchestrator(
            question_gen=question_gen,
            evaluator=evaluator,
            follow_up=follow_up,
            summarizer=summarizer,
            session_ttl_seconds=config.app.session_ttl_seconds,
            obs=obs,
            redis_client=redis_client,
        )
        services["orchestrator"] = orchestrator
        app.state.pending.discard("orchestrator")
        logger.info("[init] Orchestrator: OK")
    except Exception as e:
        app.state.init_errors["rag"] = str(e)
        app.state.init_errors["orchestrator"] = str(e)
        logger.error("[init] RAG/Orchestrator FAILED: %s", e, exc_info=True)
    finally:
        app.state.pending.discard("rag")
        app.state.pending.discard("orchestrator")


async def _warmup_whisper():
    """Load the local Whisper ASR model once, in the background, so the first
    voice request is fast and never blocks server readiness."""
    try:
        from voice.asr import _get_whisper_model
        _get_whisper_model("tiny")
        logger.info("[init] Whisper ASR model: warmed up")
    except Exception as e:
        logger.warning("[init] Whisper warmup skipped (ASR falls back to cloud/Dashscope if configured): %s", e)


class _OllamaLLM:
    """Minimal Ollama client wrapper."""
    def __init__(self, model: str, host: str):
        self.model = model
        self.host = host

    def invoke(self, prompt: str) -> str:
        import ollama
        client = ollama.Client(host=self.host)
        resp = client.generate(model=self.model, prompt=prompt)
        return resp.get("response", "")

    async def generate(self, prompt: str) -> str:
        import asyncio
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, self.invoke, prompt)


# ──────────────────────────────────────────────
# App
# ──────────────────────────────────────────────
app = FastAPI(
    title="Interview Agent Platform v4",
    version="4.0.0",
    lifespan=lifespan,
)

# Parse CORS allowed origins — never combine "*" with credentials.
# In production (DEV_MODE off) a bare "*" is a misconfiguration: any web origin
# may call the API. We keep it functionally safe (credentials disabled) but warn.
if config.app.cors_allow_origins == "*":
    allow_origins = ["*"]
    allow_credentials = False
    if not _DEV_MODE:
        logger.warning(
            "CORS_ALLOW_ORIGINS='*' in non-dev mode — any web origin may call this "
            "API. Set CORS_ALLOW_ORIGINS to your frontend domains for production."
        )
else:
    allow_origins = [o.strip() for o in config.app.cors_allow_origins.split(",") if o.strip()]
    allow_credentials = True

app.add_middleware(
    CORSMiddleware,
    allow_origins=allow_origins,
    allow_credentials=allow_credentials,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)


@app.get("/")
async def root():
    return {
        "name": "Interview Agent Platform",
        "version": "4.0.0",
        "endpoints": {
            "REST": "/api/interview/*",
            "WebSocket": "/ws/interview/{id}",
            "Voice TTS": "/api/voice/tts",
            "Voice ASR": "/api/voice/asr",
            "Voice ASR Stream": "/ws/asr/{cid}",
            "Knowledge": "/api/knowledge/*",
            "Auth": "/api/auth/wx-login",
            "History": "/api/interview/history",
        },
    }


@app.get("/health")
async def health():
    """Health check exposing each component's init status.

    Components still loading in the background (e.g. the RAG pipeline during
    the first ~20s after boot) are reported under both ``degraded_components``
    and ``starting`` — the server is up and serving non-RAG endpoints, but
    interview/knowledge calls should retry shortly.
    """
    services = getattr(app.state, "services", {})
    init_errors = getattr(app.state, "init_errors", {})
    pending = getattr(app.state, "pending", set())
    components = {
        "db": "db" in services,
        "retriever": "retriever" in services,
        "llm": "llm" in services,
        "orchestrator": "orchestrator" in services,
    }
    # Do NOT expose raw exception strings (they may contain DB URLs / passwords).
    # Return only the names of components that failed or are still loading.
    degraded_components = sorted(
        set(init_errors.keys())
        | {name for name, ready in components.items() if not ready and name in pending}
    )
    overall = "ok" if (components["db"] and components["orchestrator"]) else "degraded"
    return {
        "status": overall,
        "components": components,
        "degraded_components": degraded_components,
        "starting": sorted(pending),
    }


# Register routes
from api.interview import router as interview_router
from api.auth import router as auth_router
from api.history import router as history_router
from api.billing import router as billing_router
app.include_router(interview_router)
app.include_router(auth_router)
app.include_router(history_router)
app.include_router(billing_router)

# Static assets (e.g. Mermaid renderer used by the mini-program web-view).
_STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
os.makedirs(_STATIC_DIR, exist_ok=True)
app.mount("/static", StaticFiles(directory=_STATIC_DIR), name="static")


# ──────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────
if __name__ == "__main__":
    import argparse
    import uvicorn

    parser = argparse.ArgumentParser(description="Interview Agent Platform")
    parser.add_argument("--host", default=config.app.host)
    parser.add_argument("--port", type=int, default=config.app.port)
    parser.add_argument("--reload", action="store_true")
    args = parser.parse_args()

    uvicorn.run(
        "main:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
        ws_ping_interval=60,      # 容忍较长的最终解码(本地 tiny 模型对长语音可能需数十秒)
        ws_ping_timeout=120,      # 避免 keepalive 在解码期间误杀连接
    )
