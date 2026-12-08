"""
API Routes: interview REST + WebSocket + voice + knowledge endpoints.
"""

import json
import os
import uuid
import unicodedata
from datetime import datetime
from fastapi import APIRouter, WebSocket, WebSocketDisconnect, HTTPException, UploadFile, File, Request, Body, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from typing import List, Optional
import asyncio
import io
import logging
import time

from rate_limiter import rate_limit_api
from api.deps import get_current_user

router = APIRouter()
logger = logging.getLogger(__name__)


# --- Request/Response models ---
class StartInterviewRequest(BaseModel):
    position: str = Field("Java Developer", max_length=100)
    level: str = Field("P6", max_length=20)
    tech_stack: List[str] = Field(default_factory=lambda: ["Java"], max_length=10, min_length=1)
    question_count: int = Field(5, ge=1, le=20)
    user_material: str = Field("", max_length=5000)
    knowledge_source: str = Field("rag_only", max_length=20)
    user_questions: List[str] = Field(default_factory=list, max_length=30)

    def model_post_init(self, __context) -> None:
        # 归一化知识来源取值，非法值回退到默认 rag_only
        if self.knowledge_source not in ("rag_only", "my_material", "both"):
            self.knowledge_source = "rag_only"
        # 收敛用户自定义题目：每条限长 500，最多 30 条，去空
        cleaned = []
        for q in self.user_questions:
            q = (q or "").strip()
            if q:
                cleaned.append(q[:500])
        self.user_questions = cleaned


class SubmitAnswerRequest(BaseModel):
    answer: str = Field(..., max_length=10000)


# --- WebSocket manager (asyncio.Lock safe for event loop) ---
class WSManager:
    def __init__(self):
        self.connections: dict = {}
        self._lock = asyncio.Lock()

    async def connect(self, ws: WebSocket, iid: str):
        await ws.accept()
        async with self._lock:
            self.connections[iid] = ws

    def disconnect(self, iid: str):
        self.connections.pop(iid, None)

    async def send(self, iid: str, msg: dict):
        async with self._lock:
            ws = self.connections.get(iid)
        if ws is not None:
            try:
                await ws.send_json(msg)
            except Exception:
                # socket already closed
                self.connections.pop(iid, None)


ws_manager = WSManager()


async def get_services(request):
    """Lazy-load orchestrator and services from app state."""
    return request.app.state.services


# --- REST endpoints ---
@router.post("/api/interview/start")
async def start_interview(req: StartInterviewRequest, request: Request, _: None = Depends(rate_limit_api)):
    from agent.state import InterviewConfig
    from api.deps import get_optional_user, DEV_MODE
    services = await get_services(request)
    orchestrator = services.get("orchestrator")
    if not orchestrator:
        raise HTTPException(500, "服务未初始化")

    user = await get_optional_user(request)
    if user:
        user_id = user["user_id"]
    elif DEV_MODE:
        user_id = "dev_user"
    else:
        raise HTTPException(401, "需要登录")

    iid = str(uuid.uuid4())
    cfg = InterviewConfig(
        position=req.position, level=req.level,
        tech_stack=req.tech_stack, question_count=req.question_count,
        user_material=req.user_material, knowledge_source=req.knowledge_source,
        user_questions=req.user_questions,
    )
    result = await orchestrator.start_interview(iid, cfg, user_id=user_id)
    return result


@router.post("/api/interview/{iid}/answer")
async def submit_answer(iid: str, req: SubmitAnswerRequest, request: Request, _: None = Depends(rate_limit_api)):
    from api.deps import get_current_user
    await get_current_user(request)
    services = await get_services(request)
    orchestrator = services.get("orchestrator")
    if not orchestrator:
        raise HTTPException(500, "服务未初始化")

    result = await orchestrator.submit_answer(iid, req.answer)
    return result


@router.get("/api/interview/{iid}/summary")
async def get_summary(iid: str, request: Request, _: None = Depends(rate_limit_api)):
    from api.deps import get_current_user
    await get_current_user(request)
    services = await get_services(request)
    orchestrator = services.get("orchestrator")
    if not orchestrator:
        raise HTTPException(500, "服务未初始化")

    result = await orchestrator.get_summary(iid)
    return result


@router.get("/api/interview/{iid}/state")
async def get_state(iid: str, request: Request, _: None = Depends(rate_limit_api)):
    from api.deps import get_current_user
    await get_current_user(request)
    services = await get_services(request)
    orchestrator = services.get("orchestrator")
    if not orchestrator:
        raise HTTPException(500, "服务未初始化")

    state = await orchestrator.get_state(iid)
    if not state:
        raise HTTPException(404, "面试不存在")
    return state.dict()


@router.post("/api/admin/cleanup")
async def cleanup_expired(request: Request, _: None = Depends(rate_limit_api)):
    """Clean up expired interview sessions. Requires login."""
    from api.deps import get_current_user
    await get_current_user(request)
    services = await get_services(request)
    orchestrator = services.get("orchestrator")
    if not orchestrator:
        raise HTTPException(500, "服务未初始化")
    removed = await orchestrator.cleanup_expired_sessions()
    return {"removed": removed}


# --- WebSocket ---
@router.websocket("/ws/interview/{iid}")
async def ws_interview(ws: WebSocket, iid: str):
    token = ws.query_params.get("token", "")
    user_id = None
    if token:
        from api.auth import validate_token
        session = await validate_token(token)
        if session:
            user_id = session.get("user_id")
    # Dev-mode fallback (mirrors the REST /interview/start endpoint): when
    # DEV_MODE is on, a token is not required so the web client can use the
    # real-time WebSocket channel during local development without a login.
    if not user_id:
        from api.deps import DEV_MODE
        if DEV_MODE:
            user_id = "dev_user"
    if not user_id:
        await ws.close(code=4001, reason="认证 token 无效")
        return
    await ws_manager.connect(ws, iid)
    services = ws.app.state.services
    orchestrator = services.get("orchestrator")

    await ws_manager.send(iid, {
        "type": "connected", "interview_id": iid,
        "message": "连接成功", "timestamp": datetime.now().isoformat(),
    })

    try:
        while True:
            data = json.loads(await ws.receive_text())
            msg_type = data.get("type", "")

            # 编排器在后台任务中加载，启动后约 20s 内可能为 None；
            # 告知客户端稍后重试，而不是直接让 WebSocket 崩溃。
            services = ws.app.state.services
            orchestrator = services.get("orchestrator")
            if orchestrator is None:
                await ws_manager.send(iid, {
                    "type": "error",
                    "message": "AI 模型加载中，请稍候重试",
                })
                continue

            if msg_type == "start_interview":
                from agent.state import InterviewConfig
                cfg = InterviewConfig(
                    position=data.get("position", "Java Developer"),
                    level=data.get("level", "P6"),
                    tech_stack=data.get("tech_stack", ["Java"]),
                    question_count=data.get("question_count", 5),
                    user_material=data.get("user_material", ""),
                    knowledge_source=data.get("knowledge_source", "rag_only"),
                    user_questions=data.get("user_questions", []),
                )
                result = await orchestrator.start_interview(iid, cfg, user_id=user_id)
                q = result.get("current_question", {})
                await ws_manager.send(iid, {
                    "type": "question", "question_index": 0,
                    "question": q.get("question"), "category": q.get("category"),
                    "difficulty": q.get("difficulty"),
                    "total_questions": result.get("total_questions"),
                })

            elif msg_type == "submit_answer":
                result = await orchestrator.submit_answer(iid, data.get("answer", ""), user_id=user_id)
                # Single consolidated message: orchestrator already sets the right type
                await ws_manager.send(iid, result)

            elif msg_type == "get_summary":
                summary = await orchestrator.get_summary(iid)
                await ws_manager.send(iid, summary)

            elif msg_type == "ping":
                await ws_manager.send(iid, {"type": "pong",
                    "timestamp": datetime.now().isoformat()})

    except WebSocketDisconnect:
        ws_manager.disconnect(iid)
        if orchestrator:
            await orchestrator.remove_session(iid)


# --- Voice endpoints ---
@router.post("/api/voice/tts")
async def text_to_speech_endpoint(req: dict, request: Request, _: None = Depends(rate_limit_api)):
    """Generate TTS audio from text."""
    await get_current_user(request)
    from voice.tts import text_to_speech
    from config import config as cfg

    text = req.get("text", "")
    if not text:
        raise HTTPException(400, "text is required")
    if len(text) > 5000:
        raise HTTPException(413, "文本过长，最大支持5000字符")

    audio = await text_to_speech(
        text=text,
        provider=req.get("provider", cfg.tts.provider),
        voice=req.get("voice", cfg.tts.voice),
        api_key=cfg.tts.qianwen_api_key,
    )
    return StreamingResponse(io.BytesIO(audio),
                             media_type="audio/mpeg",
                             headers={"Content-Disposition": "inline"})


@router.post("/api/voice/asr")
async def speech_to_text(request: Request, file: UploadFile = File(...), _: None = Depends(rate_limit_api)):
    """Transcribe audio to text."""
    user = await get_current_user(request)
    user_id = user.get("user_id") if isinstance(user, dict) else None
    MAX_FILE_SIZE = 10 * 1024 * 1024  # 10MB
    from voice.asr import transcribe
    from config import config as cfg

    audio_bytes = b''
    chunk_size = 1024 * 1024  # 1MB chunks
    while True:
        chunk = await file.read(chunk_size)
        if not chunk:
            break
        if len(audio_bytes) + len(chunk) > MAX_FILE_SIZE:
            raise HTTPException(413, "音频文件过大，最大支持10MB")
        audio_bytes += chunk

    # language=None -> ASR 自动检测语种(中英混说时英文专名更易原样保留，
    # 不再被强制按中文音译)。词表还原(_restore_tech_terms)再做兜底修正。
    # llm_client: 启用时用 LLM 做技术语境二次纠错(贴合技术、修正音近/形近误识)，
    # 配额不足/异常时 transcribe 内部自动退回字典修正结果。
    llm_client = request.app.state.services.get("llm_client") if cfg.asr.llm_correction else None
    text = await transcribe(
        audio_bytes, model=cfg.asr.provider, language=None,
        llm_client=llm_client, user_id=user_id,
    )
    # transcribe() returns a bracketed error marker string (e.g. "[语音识别失败: ...]")
    # when the ASR backend is unavailable. Surface it as a proper HTTP error so the
    # client degrades gracefully (prompts manual input) instead of inserting the
    # error text into the answer field.
    if text.startswith("["):
        raise HTTPException(503, "语音识别服务暂不可用，请手动输入")
    return {"text": text}


# --- Streaming ASR over WebSocket (real-time interim transcription) ---
@router.websocket("/ws/asr/{cid}")
async def ws_asr(ws: WebSocket, cid: str):
    """实时流式语音转写(边说边出字的「实时感」)。

    客户端按固定 timeslice(如 1s)把 MediaRecorder 产出的 webm 分片以
    二进制帧持续推送到本端点;服务端累积后周期性(每 ~2.5s)对已完成缓冲做
    整段解码,把 interim 结果以 {type:"partial"} 推回,实现"边说边出字"。
    客户端发送 {type:"end"} 或断连后,服务端对完整缓冲做一次最终解码并推
    {type:"final"}(含技术专名兜底修正),随后关闭。

    相比原 REST /api/voice/asr(录完整段再上传),流式方案在说话过程中就能
    看到初步转写,体验更接近实时字幕。
    """
    # 鉴权:与面试 WS 一致(token 查询参数 + DEV_MODE 兜底)
    token = ws.query_params.get("token", "")
    user_id = None
    if token:
        from api.auth import validate_token
        session = await validate_token(token)
        if session:
            user_id = session.get("user_id")
    if not user_id:
        from api.deps import DEV_MODE
        if DEV_MODE:
            user_id = "dev_user"
    if not user_id:
        await ws.close(code=4001, reason="认证 token 无效")
        return

    await ws.accept()
    from config import config as cfg
    from voice.asr import transcribe, correct_text_with_llm
    # 仅解码（字典兜底）在子线程跑；LLM 技术语境二次纠正在主事件循环做，
    # 避免把 LLM 调用塞进解码线程。配额不足/异常时 correct_text_with_llm 内部退回。
    llm_client = ws.app.state.services.get("llm_client") if cfg.asr.llm_correction else None

    buffer = bytearray()
    last_partial_len = 0
    PARTIAL_STEP = 16 * 1024         # 缓冲每增长 ~16KB 推一次 interim(确定性,不依赖墙钟)
    MAX_PARTIAL_BYTES = 400 * 1024   # interim 单次解码上限(取末尾窗口,避免 O(n^2) 卡顿)

    def _run_async(coro):
        import asyncio as _a
        loop = _a.new_event_loop()
        try:
            return loop.run_until_complete(coro)
        finally:
            loop.close()

    async def _decode(audio: bytes) -> str:
        # whisper 解码是 CPU 密集且会阻塞事件循环,放到线程里跑,避免卡住其它连接
        return await asyncio.to_thread(
            _run_async, transcribe(audio, model=cfg.asr.provider, language=None)
        )

    async def _emit_final():
        if not buffer:
            await ws.send_json({"type": "final", "text": ""})
            return
        logger.info("ws_asr final decode start buf=%d", len(buffer))
        tt = time.time()
        try:
            text = await _decode(bytes(buffer))
            logger.info("ws_asr final decode done %.2fs", time.time() - tt)
            # LLM 技术语境二次纠错(贴合技术、修正音近/形近误识)，仅 final 阶段做，
            # 不影响 partial 的实时性；失败/配额不足时原样退回字典修正结果。
            if llm_client is not None and not text.startswith("["):
                text = await correct_text_with_llm(text, llm_client, user_id)
        except Exception as e:
            text = f"[语音识别失败: {e}]"
        if text.startswith("["):
            await ws.send_json({"type": "error", "message": text})
        else:
            await ws.send_json({"type": "final", "text": text.strip()})

    await ws.send_json({"type": "connected"})
    try:
        while True:
            msg = await ws.receive()
            # 跨 starlette 版本兼容:消息既可能是 dict 也可能是对象,统一按 dict 读
            if not isinstance(msg, dict):
                msg = {"type": getattr(msg, "type", None),
                       "text": getattr(msg, "text", None),
                       "bytes": getattr(msg, "bytes", None)}
            mtype = msg.get("type")
            if mtype == "websocket.disconnect":
                break
            text = msg.get("text")
            if text is not None:
                try:
                    data = json.loads(text)
                except Exception:
                    data = {}
                t = data.get("type", "")
                if t == "end":
                    logger.info("ws_asr got end, emitting final")
                    await _emit_final()
                    break
                elif t == "cancel":
                    await ws.send_json({"type": "cancelled"})
                    break
                # 其它文本消息(如 config)忽略
            else:
                binary = msg.get("bytes")
                if binary:
                    buffer.extend(binary)
                    if len(buffer) - last_partial_len >= PARTIAL_STEP:
                        last_partial_len = len(buffer)
                        seg = bytes(buffer) if len(buffer) <= MAX_PARTIAL_BYTES else bytes(buffer[-MAX_PARTIAL_BYTES:])
                        logger.info("ws_asr partial decode start buf=%d", len(seg))
                        tt = time.time()
                        try:
                            dec = await _decode(seg)
                            logger.info("ws_asr partial decode done %.2fs", time.time() - tt)
                            if not dec.startswith("["):
                                await ws.send_json({"type": "partial", "text": dec.strip()})
                        except Exception as e:
                            logger.warning("ws_asr partial decode failed: %s", e)
    except WebSocketDisconnect:
        logger.info("ws_asr client disconnected: %s", cid)
    except Exception as e:
        logger.exception("ws_asr unexpected error: %s", e)
    finally:
        # 断连时若还有缓冲,尝试做一次最终解码(可能已无法发送,忽略异常)
        try:
            if buffer:
                await _emit_final()
        except Exception:
            pass


# --- Knowledge base endpoints ---
@router.get("/api/knowledge/stats")
async def knowledge_stats(request: Request, _: None = Depends(rate_limit_api)):
    """Get knowledge base statistics (authenticated)."""
    await get_current_user(request)
    from config import config as cfg

    repo = cfg.rag.repo_root
    md_count = 0
    for root, dirs, files in os.walk(repo):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        md_count += sum(1 for f in files if f.endswith(".md"))

    # NOTE: intentionally do NOT echo repo_root (filesystem path disclosure).
    return {"total_md_files": md_count}


class KnowledgeSearchRequest(BaseModel):
    query: str = Field("", max_length=500)
    top_k: int = Field(5, ge=1, le=20)
    domain: str = Field("", max_length=50)


@router.post("/api/knowledge/search")
async def search_knowledge(req: KnowledgeSearchRequest, request: Request, _: None = Depends(rate_limit_api)):
    """Search the knowledge base using RAG."""
    await get_current_user(request)
    services = await get_services(request)
    retriever = services.get("retriever")
    if not retriever:
        raise HTTPException(500, "检索服务未初始化")

    query = req.query
    top_k = req.top_k
    domain = req.domain

    filters = {"domain_id": domain} if domain else None
    # Over-fetch so we can collapse duplicate documents (the same file is
    # split into several chunks; without dedup the same title appears N times).
    raw_hits = retriever.retrieve(query, top_k=max(top_k * 3, 15), filters=filters)

    # Dedup by (normalized) source, keeping the highest-scoring chunk.
    best: Dict[str, dict] = {}
    for h in raw_hits:
        meta = h.get("metadata", {})
        src = unicodedata.normalize("NFC", str(meta.get("source", ""))).replace("\\", "/")
        score = h.get("score", 0.0) or 0.0
        if src not in best or score > best[src]["score"]:
            best[src] = {
                "text": (h.get("text") or "")[:500],
                "score": round(score, 4),
                "title": meta.get("title", ""),
                "source": src,
            }

    results = sorted(best.values(), key=lambda x: x["score"], reverse=True)[:top_k]
    return {"query": query, "results": results, "total": len(results)}


@router.get("/api/knowledge/doc")
async def get_document(source: str, request: Request, _: None = Depends(rate_limit_api)):
    """Return full markdown content of a document by its source path.

    Path-traversal protected: source must resolve inside repo_root.
    """
    await get_current_user(request)
    from config import config as cfg
    from agent.utils import sanitize_path

    if not source or ".." in source.split("/"):
        raise HTTPException(400, "非法的文档路径")

    # Normalize: Windows backslash -> forward slash, and NFC unicode
    # normalization so Chinese filenames match the on-disk path exactly
    # (mini-program / search responses may carry either form).
    source = unicodedata.normalize("NFC", source).replace("\\", "/")

    real_path = sanitize_path(cfg.rag.repo_root, source)
    if real_path is None:
        raise HTTPException(403, "禁止访问该路径")
    if not os.path.isfile(real_path):
        raise HTTPException(404, "文档不存在")
    try:
        with open(real_path, "r", encoding="utf-8") as f:
            content = f.read()
        return {"source": source, "content": content, "size": len(content)}
    except Exception:
        raise HTTPException(500, "无法读取文档")
