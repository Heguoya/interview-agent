"""
Vector Store: ChromaDB (Phase1) and Redis Stack (Phase2) backends.
"""

import os
import json
import logging
from typing import List, Dict, Optional, Any

from sqlalchemy import create_engine, select, func, delete, distinct, event
from sqlalchemy.dialects.postgresql import insert as pg_insert
from db.models import KnowledgeEmbedding, Base

logger = logging.getLogger(__name__)


class VectorStore:
    def add(self, nodes, embeddings: List[List[float]]) -> None:
        raise NotImplementedError
    def search(self, query_embedding: List[float], top_k: int = 10,
               filters: Optional[Dict[str, Any]] = None) -> List[Dict]:
        raise NotImplementedError
    def delete_collection(self) -> None:
        raise NotImplementedError
    @property
    def count(self) -> int:
        raise NotImplementedError


class ChromaVectorStore(VectorStore):
    def __init__(self, collection_name: str = "interview_knowledge",
                 persist_dir: str = "./chroma_db", embedding_dim: int = 512,
                 reset: bool = False):
        import chromadb
        from chromadb.config import Settings
        self.collection_name = collection_name
        os.makedirs(persist_dir, exist_ok=True)
        self.client = chromadb.PersistentClient(
            path=persist_dir, settings=Settings(anonymized_telemetry=False))
        if reset:
            try:
                self.client.delete_collection(collection_name)
            except Exception:
                pass
            self.collection = self.client.create_collection(
                name=collection_name, metadata={"hnsw:space": "cosine"})
        else:
            try:
                self.collection = self.client.get_collection(collection_name)
            except Exception:
                self.collection = self.client.create_collection(
                    name=collection_name, metadata={"hnsw:space": "cosine"})

    def add(self, nodes, embeddings: List[List[float]]) -> None:
        ids, documents, metadatas, embs = [], [], [], []
        for i, (node, emb) in enumerate(zip(nodes, embeddings)):
            nid = node.node_id if hasattr(node, "node_id") else str(i)
            text = node.get_content() if hasattr(node, "get_content") else str(node)
            ids.append(nid)
            documents.append(str(text)[:8000])
            metadatas.append(self._clean_meta(node.metadata or {}))
            embs.append(emb)
        for i in range(0, len(ids), 1000):
            self.collection.add(ids=ids[i:i+1000], documents=documents[i:i+1000],
                                metadatas=metadatas[i:i+1000], embeddings=embs[i:i+1000])

    def search(self, query_embedding: List[float], top_k: int = 10,
               filters: Optional[Dict[str, Any]] = None) -> List[Dict]:
        where = None
        if filters:
            where = {k: ({"$in": v} if isinstance(v, list) else v) for k, v in filters.items()}
        results = self.collection.query(query_embeddings=[query_embedding], n_results=top_k,
                                        where=where, include=["documents", "metadatas", "distances"])
        hits = []
        if results["ids"] and results["ids"][0]:
            for i, did in enumerate(results["ids"][0]):
                hits.append({"id": did, "text": results["documents"][0][i],
                             "metadata": results["metadatas"][0][i],
                             "score": 1.0 - results["distances"][0][i]})
        return hits

    def delete_collection(self) -> None:
        try:
            self.client.delete_collection(self.collection_name)
        except Exception:
            pass

    @property
    def count(self) -> int:
        return self.collection.count()

    @staticmethod
    def _clean_meta(meta: Dict) -> Dict:
        return {k: (v if isinstance(v, (str, int, float, bool)) else str(v))
                for k, v in (meta or {}).items() if v is not None}


class PGVectorStore(VectorStore):
    """pgvector 后端：知识向量与业务库合一，存于 PostgreSQL 的 vector 列。

    对外保持与 ``ChromaVectorStore`` 完全一致的**同步**契约
    （``add`` / ``search`` / ``count`` / ``delete_collection``），因此
    RAG 的 ``retriever.py`` 与 ``index_builder.py`` 无需任何改动。

    内部使用独立的**同步** psycopg2 引擎（与 FastAPI 的异步
    asyncpg 引擎解耦），既不阻塞事件循环，也无需改动调用方。
    """

    def __init__(self, db_url: str, embedding_dim: int = 512,
                 collection_name: str = "interview_knowledge", reset: bool = False):
        # 将异步 URL 转为同步 psycopg2 驱动
        sync_url = db_url.replace("+asyncpg", "+psycopg2")
        if sync_url.startswith("postgresql") and "+psycopg2" not in sync_url:
            sync_url = sync_url.replace("postgresql", "postgresql+psycopg2", 1)
        self.engine = create_engine(sync_url, pool_pre_ping=True, future=True)
        self.embedding_dim = embedding_dim
        self.collection_name = collection_name

        # 注册 pgvector <-> psycopg2 适配器（读写 vector 列必需）
        try:
            from pgvector.psycopg2 import register_vector
            def _register(dbapi_conn, _):
                register_vector(dbapi_conn)
            event.listen(self.engine, "connect", _register)
        except ImportError:
            logger.warning("pgvector.psycopg2 不可用；vector 读写可能失败")

        # 确保表存在（与业务表同一 Base / 同一库）
        Base.metadata.create_all(self.engine)
        if reset:
            with self.engine.begin() as conn:
                conn.execute(delete(KnowledgeEmbedding))

    @staticmethod
    def _to_list(vec) -> List[float]:
        if hasattr(vec, "tolist"):
            return vec.tolist()
        return list(vec)

    # ── 写入 ──
    def add(self, nodes, embeddings: List[List[float]]) -> None:
        rows = []
        for node, emb in zip(nodes, embeddings):
            nid = node.node_id if hasattr(node, "node_id") else str(id(node))
            text = node.get_content() if hasattr(node, "get_content") else str(node)
            text = text.decode("utf-8") if isinstance(text, bytes) else str(text)
            meta = self._clean_meta(getattr(node, "metadata", {}) or {})
            rows.append({
                "node_id": nid,
                "text": text[:8000],
                "source": str(meta.get("source", "")),
                "metadata_json": meta,
                "embedding": self._to_list(emb),
            })
        with self.engine.begin() as conn:
            for r in rows:
                stmt = pg_insert(KnowledgeEmbedding).values(
                    node_id=r["node_id"], text=r["text"], source=r["source"],
                    metadata_json=r["metadata_json"], embedding=r["embedding"],
                ).on_conflict_do_update(
                    index_elements=["node_id"],
                    set_={
                        "text": r["text"], "source": r["source"],
                        "metadata_json": r["metadata_json"], "embedding": r["embedding"],
                    },
                )
                conn.execute(stmt)

    # ── 检索 ──
    def search(self, query_embedding: List[float], top_k: int = 10,
               filters: Optional[Dict[str, Any]] = None) -> List[Dict]:
        q = self._to_list(query_embedding)
        dist = KnowledgeEmbedding.embedding.cosine_distance(q)
        stmt = select(
            KnowledgeEmbedding.node_id,
            KnowledgeEmbedding.text,
            KnowledgeEmbedding.metadata_json,
            dist.label("dist"),
        )
        for k, v in (filters or {}).items():
            # jsonb_extract_path_text 返回去引号的文本，可直接与字符串比较
            qcol = func.json_extract_path_text(KnowledgeEmbedding.metadata_json, k)
            if isinstance(v, list):
                stmt = stmt.where(qcol.in_([str(x) for x in v]))
            else:
                stmt = stmt.where(qcol == str(v))
        stmt = stmt.order_by(dist).limit(top_k)

        hits = []
        with self.engine.connect() as conn:
            for nid, txt, meta, d in conn.execute(stmt).all():
                hits.append({
                    "id": nid,
                    "text": txt,
                    "metadata": meta or {},
                    "score": 1.0 - float(d),
                })
        return hits

    # ── 运维 ──
    def delete_collection(self) -> None:
        with self.engine.begin() as conn:
            conn.execute(delete(KnowledgeEmbedding))

    @property
    def count(self) -> int:
        with self.engine.connect() as conn:
            return conn.execute(
                select(func.count()).select_from(KnowledgeEmbedding)
            ).scalar_one()

    def get_indexed_sources(self) -> set:
        """返回已索引的去重 source 集合（供增量构建跳过）。"""
        with self.engine.connect() as conn:
            rows = conn.execute(select(distinct(KnowledgeEmbedding.source))).all()
        return {r[0] for r in rows if r[0]}

    @staticmethod
    def _clean_meta(meta: Dict) -> Dict:
        return {k: (v if isinstance(v, (str, int, float, bool)) else str(v))
                for k, v in (meta or {}).items() if v is not None}


def create_vector_store(backend: str = "chromadb", persist_dir: str = "./chroma_db",
                         embedding_dim: int = 512, **kwargs) -> VectorStore:
    if backend == "chromadb":
        kwargs.pop("redis_url", None)
        kwargs.pop("db_url", None)
        kwargs.pop("collection_name", None)
        return ChromaVectorStore(persist_dir=persist_dir, embedding_dim=embedding_dim, **kwargs)
    elif backend == "redis":
        from .vector_store_redis import RedisVectorStore
        return RedisVectorStore(embedding_dim=embedding_dim, **kwargs)
    elif backend == "pgvector":
        db_url = kwargs.pop("db_url", None)
        if not db_url:
            from db.database import get_db_url
            db_url = get_db_url()
        return PGVectorStore(
            db_url=db_url,
            embedding_dim=embedding_dim,
            collection_name=kwargs.pop("collection_name", "interview_knowledge"),
            reset=kwargs.pop("reset", False),
        )
    raise ValueError(f"Unknown vector store backend: {backend}")
