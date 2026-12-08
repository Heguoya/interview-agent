"""
Async database engine and session management.
Uses aiosqlite for SQLite — production can swap to PostgreSQL by changing the URL.
"""

import os
import logging
from typing import AsyncGenerator

from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession

from .models import Base

logger = logging.getLogger(__name__)

_engine = None
_SessionLocal = None


def _default_pg_url() -> str:
    pw = os.getenv("POSTGRES_PASSWORD", "root")
    return f"postgresql+asyncpg://postgres:{pw}@localhost:5432/postgres"


def get_db_url() -> str:
    return os.getenv("DB_PATH", _default_pg_url())


async def _migrate_missing_columns(conn, db_url: str) -> None:
    """补齐模型里有、但数据库已存在表中缺失的列。

    ``Base.metadata.create_all`` 只建表、不 ALTER 已存在的表，因此当某个
    列（如 ``auth_sessions.unionid``）在库创建之后才加入模型时，该行会缺失，
    导致每次重启加载会话缓存失败、已登录 token 全部失效。这里做一次补齐。

    注意：所有反射（has_table / get_columns）必须在 ``run_sync`` 内完成，
    否则会触发 SQLAlchemy 的 greenlet 保护（MissingGreenlet）。
    """
    from sqlalchemy import inspect as sa_inspect

    is_pg = db_url.startswith("postgresql")

    def _inspect(sync_conn):
        insp = sa_inspect(sync_conn)
        result = {}
        for table in Base.metadata.tables.values():
            if not insp.has_table(table.name):
                continue
            result[table.name] = {c["name"] for c in insp.get_columns(table.name)}
        return result

    existing_by_table = await conn.run_sync(_inspect)

    for table in Base.metadata.tables.values():
        existing = existing_by_table.get(table.name)
        if existing is None:
            continue
        for col in table.columns:
            if col.name in existing:
                continue
            try:
                if is_pg:
                    from sqlalchemy.dialects import postgresql
                    col_type = col.type.compile(dialect=postgresql.dialect())
                else:
                    col_type = col.type.compile(dialect=conn.dialect)
                nullability = "NULL" if col.nullable else "NOT NULL"
                await conn.exec_driver_sql(
                    f'ALTER TABLE {table.name} ADD COLUMN {col.name} {col_type} {nullability}'
                )
                logger.info("Migration: added missing column %s.%s", table.name, col.name)
            except Exception as e:  # pragma: no cover - non-fatal
                logger.warning(
                    "Migration: skip column %s.%s: %s", table.name, col.name, e
                )


async def init_db(db_url: str | None = None) -> None:
    """Create tables if they don't exist. Call once at startup."""
    global _engine, _SessionLocal
    db_url = db_url or get_db_url()

    # Ensure parent directory exists for SQLite
    if db_url.startswith("sqlite"):
        db_file = db_url.split(":///")[-1]
        db_dir = os.path.dirname(db_file) if db_file else "."
        os.makedirs(db_dir, exist_ok=True)

    _engine = create_async_engine(db_url, echo=False, pool_pre_ping=True)
    _SessionLocal = async_sessionmaker(_engine, expire_on_commit=False, class_=AsyncSession)

    async with _engine.begin() as conn:
        if db_url.startswith("postgresql"):
            # pgvector 扩展是 knowledge_embeddings 表（vector 列）的前置依赖
            await conn.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS vector")
        await conn.run_sync(Base.metadata.create_all)
        # create_all 不会给已存在的表加列；补齐模型里新增但库里缺失的列，
        # 避免像 auth_sessions.unionid 这类字段漂移导致每次重启加载会话失败。
        await _migrate_missing_columns(conn, db_url)
        if db_url.startswith("postgresql"):
            # HNSW 余弦索引用于加速 ANN 检索；建失败则退回顺序扫描（非致命）
            try:
                await conn.exec_driver_sql(
                    "CREATE INDEX IF NOT EXISTS ix_knowledge_embeddings_embedding "
                    "ON knowledge_embeddings USING hnsw (embedding vector_cosine_ops)"
                )
            except Exception as e:  # pragma: no cover - non-fatal
                logger.warning(
                    "HNSW 索引创建跳过（将使用顺序扫描）：%s", e
                )

    logger.info("Database initialized: %s", db_url)


async def close_db() -> None:
    """Dispose engine connections. Call at shutdown."""
    global _engine
    if _engine:
        await _engine.dispose()
        _engine = None
        logger.info("Database connections closed")


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency that yields an async DB session."""
    if _SessionLocal is None:
        raise RuntimeError("Database not initialized — call init_db() first")
    async with _SessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


def get_session_local():
    """Return the async session factory (``async_sessionmaker``).

    Used by modules that need a standalone session outside the request
    lifecycle (billing quota checks, background tasks). Returns ``None`` if
    the database has not been initialized yet.
    """
    return _SessionLocal
