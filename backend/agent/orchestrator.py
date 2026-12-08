"""
Interview Orchestrator: manages the full interview lifecycle via WebSocket.

Concurrency: uses asyncio.Lock for session map (safe inside FastAPI event loop).
State isolation: interview_id is passed explicitly to evaluator/retriever —
NO shared mutable instance attributes across sessions.
"""

import time
import logging
from typing import Dict, Optional, Tuple
from asyncio import Lock
from .state import InterviewState, InterviewConfig, QuestionRecord, AnswerEvaluation
from .question_generator import QuestionGenerator
from .answer_evaluator import AnswerEvaluator
from .follow_up import FollowUpGenerator
from .summarizer import Summarizer

logger = logging.getLogger(__name__)


# ── Pydantic version-agnostic serialization ──
# pydantic v2 deprecates .json()/.parse_raw(); prefer model_dump_json()/model_validate_json().
def _state_to_json(state: InterviewState) -> str:
    if hasattr(state, "model_dump_json"):
        return state.model_dump_json()
    return state.json()


def _state_from_json(data: str) -> InterviewState:
    if hasattr(InterviewState, "model_validate_json"):
        return InterviewState.model_validate_json(data)
    return InterviewState.parse_raw(data)


class InterviewOrchestrator:
    def __init__(self, question_gen: QuestionGenerator, evaluator: AnswerEvaluator,
                 follow_up: FollowUpGenerator, summarizer: Summarizer,
                 session_ttl_seconds: int = 3600, obs=None, redis_client=None):
        self.question_gen = question_gen
        self.evaluator = evaluator
        self.follow_up = follow_up
        self.summarizer = summarizer
        self.obs = obs
        self.redis = redis_client
        # In-memory fallback when no Redis client is available.
        self._local_sessions: Dict[str, Tuple[InterviewState, float]] = {}
        self._lock = Lock()
        self._session_ttl = session_ttl_seconds

    async def start_interview(self, interview_id: str, config: InterviewConfig,
                              user_id: str = "dev_user") -> dict:
        """Start a new interview session."""
        state = InterviewState(interview_id=interview_id, config=config)
        state.user_id = user_id

        # ── Billing gate (Phase 2.7) ──
        # Free / over-quota users are served by the rule engine (the wrapped
        # metered client returns None, and the agents fall back). We record the
        # decision so the response can surface a "downgraded" notice.
        from billing.quota import check_quota, record_usage
        decision = await check_quota(user_id, estimated_tokens=200)
        downgraded = not decision.allowed
        quota_reason = decision.reason if downgraded else ""

        questions = await self.question_gen.generate_questions(
            tech_stack=config.tech_stack,
            level=config.level,
            count=config.question_count,
            user_id=user_id,
            user_material=config.user_material,
            knowledge_source=config.knowledge_source,
            user_questions=config.user_questions,
        )
        state.questions = questions
        state.status = "waiting_answer"

        # Meter question consumption (all tiers) so the daily cap + credits are
        # enforced. This is the "question" resource the quota gate counts.
        try:
            for _q in questions:
                await record_usage(user_id, 0, model="question")
        except Exception as e:
            logger.warning("[orchestrator] record question usage failed: %s", e)

        await self._save_state(interview_id, state)

        # Persist session start to DB (best-effort)
        try:
            from db.database import _SessionLocal
            from db.models import InterviewSession
            if _SessionLocal is not None:
                from sqlalchemy import select
                async with _SessionLocal() as session:
                    existing = await session.execute(
                        select(InterviewSession).where(InterviewSession.id == interview_id)
                    )
                    record = existing.scalars().first()
                    if record is None:
                        record = InterviewSession(id=interview_id)
                        session.add(record)
                    record.user_id = user_id
                    record.position = config.position
                    record.level = config.level
                    record.tech_stack = config.tech_stack
                    record.total_questions = len(questions)
                    record.status = "in_progress"
                    await session.commit()
        except Exception as e:
            logger.warning("[orchestrator] failed to persist session start: %s", e)

        return {
            "type": "interview_started",
            "interview_id": interview_id,
            "total_questions": len(questions),
            "current_question": self._serialize_question(questions[0], 0) if questions else None,
            "questions": [self._serialize_question(q, i) for i, q in enumerate(questions)],
            "downgraded": downgraded,
            "quota_reason": quota_reason,
        }

    async def submit_answer(self, interview_id: str, answer: str,
                             user_id: Optional[str] = None) -> dict:
        """Process an answer submission."""
        state = await self.get_state(interview_id)
        if not state:
            return {"type": "error", "message": "面试不存在或已过期"}

        if state.is_complete:
            return {"type": "error", "message": "面试已结束"}

        current_q = state.current_question
        if not current_q:
            return {"type": "error", "message": "没有当前题目"}

        question_text = current_q.get("question", "")
        tech = state.config.tech_stack[0] if state.config.tech_stack else ""
        if user_id is not None:
            state.user_id = user_id
        user_id = getattr(state, "user_id", "dev_user")

        # ── Billing gate (Phase 2.7) ──
        from billing.quota import check_quota
        decision = await check_quota(user_id, estimated_tokens=len(answer) // 4 + 50)
        downgraded = not decision.allowed
        quota_reason = decision.reason if downgraded else ""

        # Evaluate — pass interview_id + user_id explicitly (no shared mutable state)
        evaluation_data = await self.evaluator.evaluate(
            question_text, answer, tech, interview_id=interview_id, user_id=user_id
        )
        # Graceful fallback if the evaluator produced nothing (rule engine unavailable).
        if evaluation_data is None:
            evaluation_data = {
                "accuracy": 0, "depth": 0, "practice": 0, "expression": 0, "impression": 0,
                "total_score": 0, "grade": "N/A",
                "feedback": "评估暂不可用，请稍后重试或升级解锁 AI 深度评估。",
                "missing_points": [], "improvement": "",
            }
        evaluation = AnswerEvaluation(**evaluation_data)

        # ── 会员满分回答（full-score answer）──
        # 仅付费会员（decision.allowed 通过 且 plan 开启 full_score_answer
        # 特性）生成一份「满分级别』标准回答。免费/降级用户不生成，
        # 前端据此隐藏卡片并展示升级引导。生成复用同一计量 LLM 客户端，
        # 若因配额/异常返回空则优雅跳过（model_answer 置空）。
        model_answer = ""
        if decision.allowed and decision.plan.features.get("full_score_answer"):
            try:
                ctx = ""
                if self.evaluator.retriever:
                    ctx = self.evaluator.retriever.retrieve_context(
                        question_text, top_k=3, interview_id=interview_id
                    )
                model_answer = await self.evaluator.generate_full_score_answer(
                    question_text, tech=tech, context=ctx, user_id=user_id
                ) or ""
            except Exception as e:
                logger.warning("[orchestrator] full score answer failed: %s", e)
                model_answer = ""
        evaluation.model_answer = model_answer

        # Check if follow-up is needed (skip LLM follow-up for downgraded users)
        should_follow = await self.follow_up.should_follow_up(evaluation_data)
        follow_up_q = None
        if should_follow:
            follow_up_q = await self.follow_up.generate(
                question_text, answer, evaluation_data, user_id=user_id
            )

        # Record
        record = QuestionRecord(
            question=question_text,
            category=current_q.get("category", ""),
            difficulty=current_q.get("difficulty", "medium"),
            answer=answer,
            evaluation=evaluation,
            follow_up_question=follow_up_q,
        )
        state.records.append(record)

        # Persist question record to DB (best-effort)
        try:
            from db.database import _SessionLocal
            from db.models import QuestionRecord as QuestionRecordModel
            from sqlalchemy import select
            if _SessionLocal is not None:
                async with _SessionLocal() as session:
                    qr = QuestionRecordModel(
                        session_id=interview_id,
                        question_index=len(state.records) - 1,
                        question=question_text[:2000],
                        category=current_q.get("category", ""),
                        difficulty=current_q.get("difficulty", "medium"),
                        answer=answer[:5000],
                        score=evaluation.total_score,
                        grade=evaluation.grade,
                        feedback=(evaluation.feedback or "")[:2000],
                        missing_points=evaluation.missing_points,
                    )
                    session.add(qr)
                    await session.commit()
        except Exception as e:
            logger.warning("[orchestrator] failed to persist question record: %s", e)

        # 记录“被回答的题目”的索引(推进前)，用于前端正确标注“这是第几题的评估”。
        # 注意：advance() 之后 state.current_index 会变成下一题，所以必须在此之前取值，
        # 否则 question_index 会整体 +1（曾被误报为“下一题”，导致评估与题目错位）。
        answered_index = state.current_index

        # Advance
        state.advance()

        await self._touch_session(interview_id, state)

        result = {
            "type": "evaluation",
            "question_index": answered_index,
            "answered_question": self._serialize_question(current_q, answered_index),
            "evaluation": evaluation.dict(),
            "follow_up_question": follow_up_q,
            "has_next": not state.is_complete,
            "downgraded": downgraded,
            "quota_reason": quota_reason,
            # Frontend compat fields
            "grade": evaluation.grade,
            "score": evaluation.total_score,
            "feedback": evaluation.feedback or "建议补充更多细节和量化数据",
            "reference_answer": current_q.get("reference_answer", "") or "暂无参考答案，建议结合实际项目经验回答",
            # 会员专属：满分级别标准回答（免费/降级用户为空字符串）
            "model_answer": evaluation.model_answer or "",
        }

        if not state.is_complete:
            next_q = state.current_question
            result["next_question"] = self._serialize_question(next_q, state.current_index)
        else:
            summary = await self.summarizer.summarize(
                state.records,
                state.config.dict(),
                user_id=user_id,
            )
            result["summary"] = summary
            result["type"] = "interview_complete"
            # Persist completion
            await self._persist_completion(interview_id, summary)

        return result

    async def _persist_completion(self, interview_id: str, summary: dict) -> None:
        try:
            from db.database import _SessionLocal
            from db.models import InterviewSession
            from sqlalchemy import select
            if _SessionLocal is None:
                return
            async with _SessionLocal() as session:
                existing = await session.execute(
                    select(InterviewSession).where(InterviewSession.id == interview_id)
                )
                record = existing.scalars().first()
                if record:
                    record.average_score = summary.get("total_score", 0)
                    record.overall_grade = summary.get("overall_grade", "")
                    record.status = "completed"
                    record.summary_json = summary
                    await session.commit()
        except Exception as e:
            logger.warning("[orchestrator] failed to persist completion: %s", e)

    async def get_summary(self, interview_id: str) -> dict:
        state = await self.get_state(interview_id)
        if not state:
            return {"type": "error", "message": "面试不存在或已过期"}

        summary = await self.summarizer.summarize(
            state.records,
            state.config.dict(),
        )
        return {"type": "summary", "summary": summary}

    async def get_state(self, interview_id: str) -> Optional[InterviewState]:
        """Get session state, checking expiration."""
        return await self._get_state(interview_id)

    async def _get_state(self, interview_id: str) -> Optional[InterviewState]:
        """Load state from Redis, falling back to in-memory dict."""
        if self.redis is not None:
            try:
                data = await self.redis.get(f"interview:{interview_id}")
                if data is None:
                    return None
                if isinstance(data, bytes):
                    data = data.decode("utf-8")
                return _state_from_json(data)
            except Exception as e:
                logger.warning("[orchestrator] redis get failed, using local fallback: %s", e)
        async with self._lock:
            entry = self._local_sessions.get(interview_id)
            if not entry:
                return None
            state, created_at = entry
            if time.time() - created_at > self._session_ttl:
                del self._local_sessions[interview_id]
                return None
            return state

    async def _save_state(self, interview_id: str, state: InterviewState):
        """Persist state to Redis (with TTL), falling back to in-memory dict."""
        if self.redis is not None:
            try:
                await self.redis.setex(
                    f"interview:{interview_id}", self._session_ttl, _state_to_json(state)
                )
                return
            except Exception as e:
                logger.warning("[orchestrator] redis save failed, using local fallback: %s", e)
        async with self._lock:
            self._local_sessions[interview_id] = (state, time.time())

    async def _touch_session(self, interview_id: str, state: InterviewState):
        await self._save_state(interview_id, state)

    async def remove_session(self, interview_id: str):
        if self.redis is not None:
            try:
                await self.redis.delete(f"interview:{interview_id}")
            except Exception as e:
                logger.warning("[orchestrator] redis delete failed: %s", e)
        async with self._lock:
            self._local_sessions.pop(interview_id, None)

    async def cleanup_expired_sessions(self) -> int:
        """Remove all expired sessions (in-memory fallback). Redis keys expire via TTL."""
        removed = 0
        async with self._lock:
            now = time.time()
            expired_ids = [
                iid for iid, (_, ts) in self._local_sessions.items()
                if now - ts > self._session_ttl
            ]
            for iid in expired_ids:
                del self._local_sessions[iid]
                removed += 1
        return removed

    @staticmethod
    def _serialize_question(q: dict, index: int) -> dict:
        return {
            "index": index,
            "question": q.get("question", ""),
            "category": q.get("category", ""),
            "difficulty": q.get("difficulty", "medium"),
        }
