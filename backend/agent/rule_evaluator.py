"""
RuleEvaluator: zero-LLM-cost scoring engine for the free tier (Phase 3.1).

Combines TF-IDF cosine similarity (vs a reference answer), keyword coverage,
structure checks, and feedback generation. Used as a fallback when the billing
gate denies an LLM call (free / over-quota users) so they are scored at $0 LLM
cost.

sklearn is imported lazily so this module stays importable without it installed;
if cosine similarity is actually needed and sklearn is missing, the evaluator
falls back to a deterministic default similarity instead of crashing.
"""

import json
import logging
import os
import re
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

try:
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity
    _SKLEARN_AVAILABLE = True
except ImportError:  # optional dependency — module must stay importable
    TfidfVectorizer = None  # type: ignore
    cosine_similarity = None  # type: ignore
    _SKLEARN_AVAILABLE = False

# Common technical keywords reused for keyword-coverage scoring.
COMMON_TECH_KEYWORDS = [
    "架构", "设计", "性能", "优化", "并发", "锁", "缓存", "数据库",
    "分布式", "消息队列", "负载均衡", "高可用", "容灾", "扩容",
    "内存", "CPU", "磁盘", "网络", "延迟", "吞吐量", "QPS", "TPS",
    "版本", "迭代", "重构", "测试", "部署", "监控", "告警",
    "容器", "云原生", "微服务", "网关", "API",
]

# Topics suggested as "missing points" when absent from the answer.
EXPECTED_TOPICS = ["并发", "缓存", "分布式", "性能", "高可用", "监控"]

# Default bank location: backend/data/free_question_bank.json
DEFAULT_BANK_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "data", "free_question_bank.json",
)


class RuleEvaluator:
    """0-LLM-cost evaluator for the free tier.

    Constructor accepts an optional *question_bank_path*. If provided and the
    file exists it is loaded so reference answers can be looked up by question
    text; semantic similarity then uses the real reference. Without a bank the
    evaluator still works using structure/keyword heuristics only.
    """

    def __init__(self, question_bank_path: Optional[str] = None,
                 default_similarity: float = 0.3):
        self.bank_path = question_bank_path or DEFAULT_BANK_PATH
        self.default_similarity = default_similarity
        self.bank = self._load_bank(self.bank_path)
        self._tfidf = None  # lazily created on first cosine call

    # ── bank loading ──
    def _load_bank(self, path: str) -> Dict[str, str]:
        if not path or not os.path.exists(path):
            logger.debug(
                "[rule_evaluator] bank not found at %s; using heuristics only", path
            )
            return {}
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            bank: Dict[str, str] = {}
            items = data.get("questions", []) if isinstance(data, dict) else data
            for item in items:
                q = (item.get("question") or "").strip()
                ref = item.get("reference") or item.get("reference_answer") or ""
                if q:
                    bank[q] = ref
            logger.info(
                "[rule_evaluator] loaded %d reference answers from %s", len(bank), path
            )
            return bank
        except Exception as e:
            logger.warning("[rule_evaluator] failed to load bank %s: %s", path, e)
            return {}

    def get_reference(self, question: str) -> str:
        """Look up the cached reference answer for *question* (empty if none)."""
        return self.bank.get((question or "").strip(), "")

    # ── public API (matches answer_evaluator._rule_fallback call site) ──
    def evaluate(self, question: str, answer: str,
                 reference: Optional[str] = None) -> Dict:
        """Evaluate *answer* to *question* with zero LLM calls.

        Returns a dict compatible with the ``AnswerEvaluation`` pydantic model
        (accuracy/depth/practice/expression/impression/total_score/grade/
        feedback/missing_points/improvement) plus a ``breakdown`` detail blob
        and ``evaluator="rule"`` for tracing.
        """
        question = question or ""
        answer = answer or ""

        ref = reference if reference else self.get_reference(question)

        # 维度 1: semantic similarity (TF-IDF cosine vs reference)
        similarity = self._cosine(answer, ref) if ref else self.default_similarity

        # 维度 2: keyword coverage
        hits = [k for k in COMMON_TECH_KEYWORDS if k.lower() in answer.lower()]
        abbreviations = set(re.findall(r"[A-Z]{2,}", answer))
        keyword_score = min(1.0, (len(hits) + len(abbreviations)) / 8)

        # 维度 3: structure completeness
        has_list = bool(re.search(r"[\n\r]\s*[\-\*]\s", answer))
        has_code = ("```" in answer) or ("\n    " in answer) or ("    " in answer)
        length_score = min(1.0, len(answer) / 400)
        struct_score = 0.10 if (has_list or has_code) else 0.0
        quant_terms = re.findall(
            r"\d+\s*(?:ms|mb|gb|qps|tps|%|万|千|亿|倍)", answer.lower()
        )
        quant_score = min(1.0, len(quant_terms) / 3)

        # weighted composite (weights sum to 1.0)
        total = (
            similarity * 0.45
            + keyword_score * 0.30
            + length_score * 0.15
            + struct_score * 0.10
        )
        score = round(total * 100)
        grade_label = self._grade(score)

        missing_points = [t for t in EXPECTED_TOPICS if t not in answer]
        feedback = self._feedback(score, hits, has_list, has_code, quant_terms)
        improvement = self._improvement(missing_points)

        return {
            # AnswerEvaluation fields — kept for downstream compatibility
            "accuracy": round(similarity * 100),
            "depth": round(keyword_score * 100),
            "practice": round(quant_score * 100),
            "expression": round(length_score * 100),
            "impression": round(min(1.0, length_score * 0.6 + struct_score) * 100),
            "total_score": score,
            "grade": grade_label,
            "feedback": feedback,
            "missing_points": missing_points,
            "improvement": improvement,
            # extras (ignored by AnswerEvaluation, used for observability)
            "breakdown": {
                "similarity": round(similarity, 3),
                "keyword_hits": hits,
                "keyword_score": round(keyword_score, 3),
                "length_score": round(length_score, 3),
                "has_list": has_list,
                "has_code": has_code,
                "quant_terms": quant_terms,
                "weights": {
                    "similarity": 0.45,
                    "keyword": 0.30,
                    "length": 0.15,
                    "structure": 0.10,
                },
            },
            "evaluator": "rule",
        }

    # ── internals ──
    def _cosine(self, a: str, b: str) -> float:
        if not _SKLEARN_AVAILABLE:
            logger.debug("[rule_evaluator] sklearn unavailable; using default similarity")
            return self.default_similarity
        try:
            if self._tfidf is None:
                # Char-level tokenizer — lightweight, no jieba dependency.
                self._tfidf = TfidfVectorizer(tokenizer=list)
            matrix = self._tfidf.fit_transform([a, b])
            return float(cosine_similarity(matrix[0], matrix[1])[0][0])
        except Exception as e:
            logger.debug("[rule_evaluator] cosine failed: %s", e)
            return self.default_similarity

    @staticmethod
    def _grade(score: int) -> str:
        if score >= 85:
            return "优秀"
        if score >= 70:
            return "良好"
        if score >= 60:
            return "基础"
        return "需加强"

    @staticmethod
    def _feedback(score: int, hits, has_list, has_code, quant_terms) -> str:
        if score >= 85:
            return "回答结构清晰、要点全面，体现了扎实的技术功底。"
        if score >= 70:
            return "回答基本到位，建议补充更多量化数据与边界场景。"
        if score >= 60:
            return "回答覆盖了主要概念，但深度和细节仍有提升空间。"
        parts = []
        if not hits:
            parts.append("几乎没有命中关键技术点")
        if not has_list and not has_code:
            parts.append("缺少列表/代码块等结构化表达")
        if not quant_terms:
            parts.append("缺少量化指标（如 QPS、延迟、数据量）")
        msg = "回答偏薄弱，" + "；".join(parts) if parts else "回答内容较少"
        return msg + "。建议结合项目实例展开。"

    @staticmethod
    def _improvement(missing_points) -> str:
        if missing_points:
            return "可进一步补充：" + "、".join(missing_points[:4])
        return "可结合真实项目场景补充更具体的实现细节与权衡。"
