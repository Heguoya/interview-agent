"""
History API — interview history persistence and retrieval.
Backed by SQLAlchemy (InterviewSession model) instead of in-memory dict.
"""

import logging
from datetime import datetime
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from typing import List, Optional, Dict, Any

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/interview", tags=["history"])


class HistoryItem(BaseModel):
    interview_id: str
    position: str = ""
    level: str = "P6"
    tech_stack: List[str] = []
    total_questions: int = 0
    average_score: float = 0.0
    overall_grade: str = ""
    status: str = "idle"
    started_at: str = ""
    completed_at: Optional[str] = None
    summary: Optional[Dict[str, Any]] = None


@router.get("/history")
async def get_history(request: Request, limit: int = 20, offset: int = 0):
    """Get interview history for the current user (auth required)."""
    from api.deps import get_current_user
    user = await get_current_user(request)

    from db.database import _SessionLocal
    from db.models import InterviewSession
    from sqlalchemy import select, desc

    if _SessionLocal is None:
        return {"total": 0, "limit": limit, "offset": offset, "items": []}

    async with _SessionLocal() as session:
        stmt = select(InterviewSession).where(InterviewSession.user_id == user["user_id"])
        stmt = stmt.order_by(desc(InterviewSession.started_at)).offset(offset).limit(limit)
        result = await session.execute(stmt)
        records = result.scalars().all()

        # Total count (same user scope)
        count_stmt = select(InterviewSession).where(InterviewSession.user_id == user["user_id"])
        total_result = await session.execute(count_stmt)
        total = len(total_result.scalars().all())

    items = [
        {
            "interview_id": r.id,
            "position": r.position or "",
            "level": r.level or "P6",
            "tech_stack": r.tech_stack or [],
            "total_questions": r.total_questions or 0,
            "average_score": r.average_score or 0,
            "overall_grade": r.overall_grade or "",
            "status": r.status or "idle",
            "started_at": r.started_at.isoformat() if r.started_at else "",
            "completed_at": r.completed_at.isoformat() if r.completed_at else None,
        }
        for r in records
    ]

    return {"total": total, "limit": limit, "offset": offset, "items": items}


@router.get("/history/{interview_id}")
async def get_history_detail(interview_id: str, request: Request):
    """Get detailed history for a specific interview."""
    from api.deps import get_current_user
    user = await get_current_user(request)

    from db.database import _SessionLocal
    from db.models import InterviewSession
    from sqlalchemy import select

    if _SessionLocal is None:
        raise HTTPException(500, "数据库未初始化")

    async with _SessionLocal() as session:
        result = await session.execute(
            select(InterviewSession).where(InterviewSession.id == interview_id)
        )
        record = result.scalars().first()

    if not record:
        raise HTTPException(404, "面试记录不存在")
    # Enforce ownership: a user may only read their own record (dev mode exempt).
    if record.user_id != user["user_id"] and user.get("auth_type") != "dev":
        raise HTTPException(404, "面试记录不存在")

    return {
        "interview_id": record.id,
        "position": record.position or "",
        "level": record.level or "P6",
        "tech_stack": record.tech_stack or [],
        "total_questions": record.total_questions or 0,
        "average_score": record.average_score or 0,
        "overall_grade": record.overall_grade or "",
        "status": record.status or "idle",
        "started_at": record.started_at.isoformat() if record.started_at else "",
        "completed_at": record.completed_at.isoformat() if record.completed_at else None,
        "summary": record.summary_json,
    }


@router.delete("/history/{interview_id}")
async def delete_history(interview_id: str, request: Request):
    """Delete a specific interview record."""
    from api.deps import get_current_user
    user = await get_current_user(request)

    from db.database import _SessionLocal
    from db.models import InterviewSession
    from sqlalchemy import delete, select

    if _SessionLocal is None:
        raise HTTPException(500, "数据库未初始化")

    async with _SessionLocal() as session:
        result = await session.execute(
            select(InterviewSession).where(InterviewSession.id == interview_id)
        )
        record = result.scalars().first()
        if not record:
            raise HTTPException(404, "面试记录不存在")
        # Enforce ownership: a user may only delete their own record (dev mode exempt).
        if record.user_id != user["user_id"] and user.get("auth_type") != "dev":
            raise HTTPException(404, "面试记录不存在")
        await session.execute(
            delete(InterviewSession).where(InterviewSession.id == interview_id)
        )
        await session.commit()

    return {"status": "deleted"}
