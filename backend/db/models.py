"""
Database models: SQLite schema for interview history + users + sessions.
"""

from datetime import datetime
from sqlalchemy import (
    Column, String, Integer, Float, Text, DateTime, JSON, create_engine,
)
from sqlalchemy.orm import declarative_base, sessionmaker
from db.utils import utcnow

Base = declarative_base()

# pgvector 扩展（导入时可选；仅 pgvector 向量库后端需要）。
# 用 try/except 守卫，使本模块在纯 SQLite 开发环境（未装 pgvector）也能正常导入。
try:
    from pgvector.sqlalchemy import Vector
    _HAS_PGVECTOR = True
except ImportError:
    Vector = None
    _HAS_PGVECTOR = False

_embedding_col_type = Vector(512) if _HAS_PGVECTOR else Text


class User(Base):
    __tablename__ = "users"

    id = Column(String, primary_key=True)  # openid / unionid / sms_phone
    auth_type = Column(String, default="")  # wechat | wechat_h5 | sms | dev
    phone = Column(String, default="")
    nickname = Column(String, default="")
    avatar = Column(String, default="")
    unionid = Column(String, default="")   # 微信开放平台 UnionID（跨 公众号/小程序 身份）
    created_at = Column(DateTime, default=utcnow)
    last_login_at = Column(DateTime, default=utcnow)


class Session(Base):
    """Auth session — token issued at login, invalidated on logout/expiry."""

    __tablename__ = "auth_sessions"

    token = Column(String, primary_key=True)
    user_id = Column(String, index=True)
    auth_type = Column(String, default="")
    phone = Column(String, default="")
    openid = Column(String, default="")
    unionid = Column(String, default="")
    created_at = Column(DateTime, default=utcnow)
    last_active = Column(DateTime, default=utcnow, index=True)


class InterviewSession(Base):
    __tablename__ = "interview_sessions"

    id = Column(String, primary_key=True)
    user_id = Column(String, default="dev_user", index=True)
    position = Column(String, default="")
    level = Column(String, default="P6")
    tech_stack = Column(JSON, default=list)
    total_questions = Column(Integer, default=0)
    average_score = Column(Float, default=0.0)
    overall_grade = Column(String, default="")
    status = Column(String, default="idle")
    started_at = Column(DateTime, default=utcnow)
    completed_at = Column(DateTime, nullable=True)
    summary_json = Column(JSON, nullable=True)


class Membership(Base):
    """当前有效权益（一行一用户）。tier 即计费模型：free|credits|subscription|lifetime。"""

    __tablename__ = "memberships"

    user_id = Column(String, primary_key=True)  # = User.id (openid/phone)
    plan_id = Column(String, default="free")     # -> Plan.id in PLAN_CATALOG
    tier = Column(String, default="free")        # free|credits|subscription|lifetime
    credits_left = Column(Integer, default=0)    # credits 模型剩余次数
    expire_at = Column(DateTime, nullable=True)  # subscription/lifetime 到期时间
    created_at = Column(DateTime, default=utcnow)


class Order(Base):
    """订单（对账 + 退款凭证）。真实微信支付在 Phase 6 接入。"""

    __tablename__ = "orders"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(String, index=True)
    plan_id = Column(String)
    amount_cents = Column(Integer, default=0)
    status = Column(String, default="pending")   # pending|paid|refunded|failed
    wx_trade_no = Column(String, default="")
    paid_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow)


class UsageLog(Base):
    """用量明细（计量 + 风控）。model 列同时充当 resource 类型。"""

    __tablename__ = "usage_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(String, index=True)
    interview_id = Column(String, default="")
    tokens = Column(Integer, default=0)
    model = Column(String, default="llm_call")   # question|llm_evaluate|llm_call|voice_*
    created_at = Column(DateTime, default=utcnow)


class QuestionRecord(Base):
    __tablename__ = "question_records"

    id = Column(Integer, primary_key=True, autoincrement=True)
    session_id = Column(String, index=True)
    question_index = Column(Integer, default=0)
    question = Column(Text, default="")
    category = Column(String, default="")
    difficulty = Column(String, default="medium")
    answer = Column(Text, default="")
    score = Column(Float, default=0.0)
    grade = Column(String, default="")
    feedback = Column(Text, default="")
    missing_points = Column(JSON, default=list)
    created_at = Column(DateTime, default=utcnow)


class KnowledgeEmbedding(Base):
    """RAG 知识向量表（与业务库 PostgreSQL 合一，存于 vector 列）。

    node_id 唯一，便于索引重建时 upsert；embedding 列使用 pgvector
    的 ``vector(512)`` 类型（bge-small-zh 维度为 512）。
    """
    __tablename__ = "knowledge_embeddings"

    id = Column(Integer, primary_key=True, autoincrement=True)
    node_id = Column(String, unique=True, index=True)
    text = Column(Text, default="")
    source = Column(String, default="", index=True)
    metadata_json = Column(JSON, default=dict)
    embedding = Column(_embedding_col_type)
    created_at = Column(DateTime, default=utcnow)


def init_db(db_url: str = "sqlite:///./interview_history.db"):
    engine = create_engine(db_url, echo=False)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)
