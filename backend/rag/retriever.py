"""
Retriever: vector search with optional cross-encoder re-ranking.

Concurrency-safe: interview_id is passed explicitly to retrieve_context —
NOT stored as shared instance state across concurrent sessions.
"""

import logging
from typing import List, Dict, Optional, Any
from threading import Lock
from .embedder import Embedder
from .vector_store import VectorStore

logger = logging.getLogger(__name__)
OBS_AVAILABLE = False
try:
    from observability import get_observability
    OBS_AVAILABLE = True
except ImportError:
    pass


class Retriever:
    def __init__(self, vector_store: VectorStore, embedder: Embedder,
                 use_reranker: bool = False, reranker_model: str = "BAAI/bge-reranker-large",
                 obs=None):
        self.vector_store = vector_store
        self.embedder = embedder
        self.use_reranker = use_reranker
        self.reranker_model = reranker_model
        self.obs = obs
        self._reranker = None
        self._reranker_lock = Lock()

    def retrieve(self, query: str, top_k: int = 5,
                 filters: Optional[Dict[str, Any]] = None) -> List[Dict]:
        fetch_k = top_k * 2 if self.use_reranker else top_k
        try:
            query_embedding = self.embedder.embed_query(query)
            hits = self.vector_store.search(query_embedding, top_k=fetch_k, filters=filters)
        except Exception as e:
            logger.warning("[retriever] query failed, fallback to non-RAG mode: %r", e)
            return []
        if self.use_reranker and len(hits) > top_k:
            hits = self._rerank(query, hits, top_k)
        return hits[:top_k]

    def retrieve_context(self, query: str, top_k: int = 3,
                         filters: Optional[Dict[str, Any]] = None,
                         max_tokens: int = 2000,
                         interview_id: str = "unknown") -> str:
        """Retrieve and assemble context. interview_id passed explicitly for tracing."""
        hits = []
        try:
            hits = self.retrieve(query, top_k=top_k, filters=filters)
        except Exception as e:
            logger.warning("[retriever] retrieve_context failed: %r", e)
            return ""

        # Record retrieval trace (fire-and-forget, never crash main flow)
        if self.obs:
            try:
                import uuid
                chunk_ids = [h.get("metadata", {}).get("source", "") for h in hits]
                scores = [h.get("rerank_score", h.get("score", 0)) for h in hits]
                self.obs.record_retrieval(
                    turn_id=str(uuid.uuid4())[:8],
                    interview_id=interview_id,
                    question=query,
                    chunk_ids=chunk_ids,
                    scores=scores,
                    metadata={"top_k": top_k, "filters": filters},
                )
            except Exception as e:
                logger.debug("[retriever] obs record failed: %s", e)

        return self._assemble(hits, max_tokens)

    def _rerank(self, query: str, hits: List[Dict], top_k: int) -> List[Dict]:
        # Double-checked locking for thread-safe lazy initialization
        if self._reranker is None:
            with self._reranker_lock:
                if self._reranker is None:
                    from sentence_transformers import CrossEncoder
                    self._reranker = CrossEncoder(self.reranker_model)
        scores = self._reranker.predict([(query, h["text"]) for h in hits])
        for i, s in enumerate(scores):
            hits[i]["rerank_score"] = float(s)
        hits.sort(key=lambda x: x.get("rerank_score", 0), reverse=True)
        return hits[:top_k]

    def _assemble(self, hits: List[Dict], max_tokens: int = 2000) -> str:
        parts = []
        estimate = 0
        for i, hit in enumerate(hits, 1):
            meta = hit.get("metadata", {})
            header = (f"[来源 {i}] {meta.get('title', '未知')} "
                      f"({meta.get('domain_name', '')} / {meta.get('topic', '')})")
            chunk_tokens = len(hit["text"]) // 3
            if estimate + chunk_tokens > max_tokens:
                break
            parts.append(f"{header}\n{hit['text']}")
            estimate += chunk_tokens
        return "\n\n---\n\n".join(parts)
