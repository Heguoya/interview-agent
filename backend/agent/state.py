"""
Interview state models — Pydantic schemas for the entire interview session.
"""

from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any
from datetime import datetime


class AnswerEvaluation(BaseModel):
    accuracy: float = 0.0          # 概念准确性 30%
    depth: float = 0.0             # 深度与广度 25%
    practice: float = 0.0          # 实践与量化 20%
    expression: float = 0.0        # 表达与结构 15%
    impression: float = 0.0        # 面试官印象 10%
    total_score: float = 0.0
    grade: str = ""
    feedback: str = ""
    missing_points: List[str] = Field(default_factory=list)
    improvement: str = ""
    model_answer: str = ""        # 会员专属：满分级别标准回答（由 LLM 生成）


class QuestionRecord(BaseModel):
    question: str
    category: str = ""
    difficulty: str = "medium"
    answer: str = ""
    evaluation: Optional[AnswerEvaluation] = None
    follow_up_question: Optional[str] = None
    follow_up_answer: Optional[str] = None


class InterviewConfig(BaseModel):
    position: str = "Java Developer"
    level: str = "P6"
    tech_stack: List[str] = Field(default_factory=lambda: ["Java"])
    question_count: int = 5
    user_material: str = ""          # 候选人粘贴的岗位JD/简历/备注，作为 RAG 补充背景
    knowledge_source: str = "rag_only"  # rag_only | my_material | both
    user_questions: List[str] = Field(default_factory=list)  # 用户自定义题目（优先于 RAG 生成，不足部分由 RAG 补足）


class InterviewState(BaseModel):
    interview_id: str
    config: InterviewConfig
    current_index: int = 0
    questions: List[Dict[str, Any]] = Field(default_factory=list)
    records: List[QuestionRecord] = Field(default_factory=list)
    status: str = "idle"  # idle | waiting_answer | evaluating | completed
    started_at: str = Field(default_factory=lambda: datetime.now().isoformat())
    completed_at: Optional[str] = None
    user_id: str = "dev_user"

    @property
    def is_complete(self) -> bool:
        return self.current_index >= len(self.questions)

    @property
    def current_question(self) -> Optional[Dict[str, Any]]:
        if self.current_index < len(self.questions):
            return self.questions[self.current_index]
        return None

    def advance(self):
        self.current_index += 1
        if self.is_complete:
            self.status = "completed"
            self.completed_at = datetime.now().isoformat()
