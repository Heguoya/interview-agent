"""
Observability: badcase logging and retrieval/evaluation trace recording.

Records every retrieval call and evaluation result to SQLite so the user
can inspect failures, compare prompt versions, and iterate on quality.
"""

import json
import hashlib
import logging
import sqlite3
import threading
import time
import os
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

# Whitelist of allowed columns — prevents SQL injection via f-string column names
_ALLOWED_COLUMNS = {
    "turn_id", "interview_id", "phase", "question", "answer",
    "query_rewritten", "retrieved_chunk_ids", "retrieved_scores",
    "eval_weights_json", "eval_result_json", "prompt_hash",
    "user_review", "metadata_json",
}


class Observability:
    """Lightweight trace recorder for RAG retrieval + evaluation quality."""

    def __init__(self, db_path: str = "./eval_traces.db"):
        self.db_path = db_path
        self._local = threading.local()
        self._init_db()

    @property
    def _conn(self) -> sqlite3.Connection:
        if not hasattr(self._local, "conn"):
            self._local.conn = sqlite3.connect(self.db_path)
            self._local.conn.execute("PRAGMA journal_mode=WAL")
            self._local.conn.execute("PRAGMA synchronous=NORMAL")
        return self._local.conn

    def _init_db(self):
        # Ensure parent directory exists (db_path may be ./data/eval_traces.db)
        db_dir = os.path.dirname(self.db_path)
        if db_dir:
            os.makedirs(db_dir, exist_ok=True)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS eval_traces (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    turn_id TEXT NOT NULL,
                    interview_id TEXT NOT NULL,
                    phase TEXT NOT NULL DEFAULT 'evaluation',
                    question TEXT,
                    answer TEXT,
                    query_rewritten TEXT,
                    retrieved_chunk_ids TEXT,
                    retrieved_scores TEXT,
                    eval_weights_json TEXT,
                    eval_result_json TEXT,
                    prompt_hash TEXT,
                    user_review TEXT,
                    metadata_json TEXT,
                    created_at TEXT DEFAULT (datetime('now'))
                )
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_traces_interview
                ON eval_traces(interview_id)
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_traces_prompt_hash
                ON eval_traces(prompt_hash)
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_traces_phase
                ON eval_traces(phase)
            """)

    def record_retrieval(
        self,
        turn_id: str,
        interview_id: str,
        question: str,
        query_rewritten: str = "",
        chunk_ids: Optional[List[str]] = None,
        scores: Optional[List[float]] = None,
        metadata: Optional[Dict] = None,
    ):
        """Record a retrieval call trace."""
        row = {
            "turn_id": turn_id,
            "interview_id": interview_id,
            "phase": "retrieval",
            "question": question,
            "query_rewritten": query_rewritten,
            "retrieved_chunk_ids": json.dumps(chunk_ids or [], ensure_ascii=False),
            "retrieved_scores": json.dumps(scores or [], ensure_ascii=False),
            "metadata_json": json.dumps(metadata or {}, ensure_ascii=False),
        }
        self._insert(row)

    def record_evaluation(
        self,
        turn_id: str,
        interview_id: str,
        question: str,
        answer: str,
        eval_result: Dict,
        prompt_hash: str = "",
        chunk_ids: Optional[List[str]] = None,
    ):
        """Record an evaluation trace."""
        row = {
            "turn_id": turn_id,
            "interview_id": interview_id,
            "phase": "evaluation",
            "question": question,
            "answer": answer,
            "eval_result_json": json.dumps(eval_result, ensure_ascii=False),
            "prompt_hash": prompt_hash,
            "retrieved_chunk_ids": json.dumps(chunk_ids or [], ensure_ascii=False),
        }
        self._insert(row)

    def _insert(self, row: Dict):
        """Insert a trace row safely. Silently skips unknown columns."""
        try:
            # Filter to allowed columns only (SQL-injection guard)
            safe = {k: v for k, v in row.items() if k in _ALLOWED_COLUMNS}
            if not safe:
                return
            columns = ", ".join(safe.keys())
            placeholders = ", ".join(["?"] * len(safe))
            self._conn.execute(
                f"INSERT INTO eval_traces ({columns}) VALUES ({placeholders})",
                list(safe.values()),
            )
            self._conn.commit()
        except Exception as e:
            # Observability must never crash the main flow, but log for visibility
            logger.debug("[observability] insert failed: %s", e)

    def query_recent(self, limit: int = 20, phase: Optional[str] = None,
                     interview_id: Optional[str] = None) -> List[Dict]:
        """Query recent traces for review."""
        c = self._conn.cursor()
        where = []
        params = []
        if phase:
            where.append("phase=?")
            params.append(phase)
        if interview_id:
            where.append("interview_id=?")
            params.append(interview_id)
        sql = "SELECT * FROM eval_traces"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(limit)
        c.execute(sql, params)
        return [dict(zip([col[0] for col in c.description], row)) for row in c.fetchall()]

    def count_by_prompt_hash(self, phase: str = "evaluation") -> Dict[str, int]:
        """Count traces grouped by prompt_hash for A/B comparison."""
        c = self._conn.cursor()
        c.execute(
            "SELECT prompt_hash, COUNT(*) as n FROM eval_traces "
            "WHERE phase=? AND prompt_hash!='' GROUP BY prompt_hash",
            (phase,),
        )
        return {row[0]: row[1] for row in c.fetchall()}

    def record_user_review(self, turn_id: str, review: str):
        """Mark a trace as reviewed by user ('good'/'bad'/'ok')."""
        self._conn.execute(
            "UPDATE eval_traces SET user_review=? WHERE turn_id=?",
            (review, turn_id),
        )
        self._conn.commit()

    @staticmethod
    def hash_prompt(prompt_text: str) -> str:
        """Short hash for prompt version tracking."""
        return hashlib.md5(prompt_text.encode("utf-8")).hexdigest()[:12]


_obs_instances: Dict[str, Observability] = {}


def get_observability(db_path: str = "./eval_traces.db") -> Observability:
    """Get or create a singleton Observability instance by db_path."""
    if db_path not in _obs_instances:
        _obs_instances[db_path] = Observability(db_path)
    return _obs_instances[db_path]
