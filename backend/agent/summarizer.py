"""
Summarizer: generates interview summary with DeepSeek-powered analysis.
"""

import json
import logging
from typing import List, Dict, Optional
from agent.utils import grade as compute_grade

logger = logging.getLogger(__name__)

SUMMARY_SYSTEM_PROMPT = (
    "你是一位资深技术面试官，需要给候选人写一份面试评估报告。"
    "报告要专业、有建设性，帮助候选人了解优势和不足。"
    "输出使用简体中文，语气自然、像真人面试官，避免生硬书面腔；表达简洁到位，不堆砌套话。"
    "技术专名（如 Redis、JVM、GC、MySQL、Kafka、Docker、Kubernetes、gRPC 等）一律保留英文原文，不要音译或翻译。"
)


class Summarizer:
    def __init__(self, llm_client=None):
        self.llm = llm_client

    async def summarize(self, records: List, config: dict, retriever=None,
                        user_id: Optional[str] = None) -> Dict:
        if not records:
            return self._empty_summary()

        scores = [r.evaluation.total_score for r in records if r.evaluation]
        avg_score = round(sum(scores) / len(scores)) if scores else 0

        # Try LLM-powered summary
        if self.llm:
            try:
                llm_summary = await self._llm_summarize(records, config, avg_score, user_id=user_id)
                if llm_summary:
                    return llm_summary
            except Exception as e:
                logger.warning(f"LLM summary failed: {e}")

        # Fallback to rule-based summary
        weakness = self._analyze_weakness(records)
        recommendations = await self._build_recommendations(records, config)

        return {
            "total_score": avg_score,
            "overall_grade": compute_grade(avg_score),
            "total_questions": len(records),
            "weaknesses": [
                {
                    "category": w[:30].replace("...", "").strip(),
                    "avg_score": 50,
                    "suggestion": "建议深入复习该领域的基础概念和常见面试题",
                    "resources": ["官方文档", "LeetCode", "源码阅读"],
                }
                for w in weakness
            ] or [
                {
                    "category": "综合表现",
                    "avg_score": avg_score,
                    "suggestion": "继续保持，可以尝试更高难度的题目",
                    "resources": ["系统设计", "源码阅读"],
                }
            ],
            "detailed_results": [
                {
                    "question": r.question,
                    "score": r.evaluation.total_score if r.evaluation else 0,
                    "grade": r.evaluation.grade if r.evaluation else "N/A",
                    "feedback": r.evaluation.feedback if r.evaluation else "",
                    "model_answer": r.evaluation.model_answer if r.evaluation else "",
                }
                for r in records
            ],
            "strengths": self._find_strengths(records),
            "recommendations": recommendations,
            "suggested_study": self._suggest_topics(weakness),
        }

    def _analyze_weakness(self, records: List) -> List[str]:
        weak = []
        for r in records:
            if r.evaluation and r.evaluation.total_score < 70:
                weak.append(f"{r.category or '综合'}: {r.question[:30]}... ({r.evaluation.grade})")
        return weak[:5] or ["综合表现尚可，无明显薄弱环节"]

    def _find_strengths(self, records: List) -> List[str]:
        strong = []
        for r in records:
            if r.evaluation and r.evaluation.total_score >= 80:
                strong.append(f"{r.category}: {r.question[:50]}")
        return strong[:3] or ["基础知识掌握扎实"]

    async def _llm_summarize(self, records: List, config: dict, avg_score: int,
                             user_id: Optional[str] = None) -> Dict:
        """Use DeepSeek to generate a comprehensive interview summary."""
        qa_details = []
        for r in records:
            qa_details.append(
                f"题目: {r.question}\n"
                f"类别: {r.category}\n"
                f"得分: {r.evaluation.total_score if r.evaluation else 0}/100\n"
                f"评价: {r.evaluation.feedback if r.evaluation else 'N/A'}"
            )
        qa_text = "\n---\n".join(qa_details)

        prompt = (
            f"以下是一场{config.get('level', 'P6')}级别{config.get('position', '技术')}"
            f"岗位面试记录，共{len(records)}题，平均分{avg_score}分。\n\n"
            f"【面试详情】\n{qa_text}\n\n"
            "请生成面试评估报告，严格返回JSON格式：\n"
            '{"overall_grade":"\u4f18\u79c0/\u826f\u597d/\u57fa\u7840/\u9700\u52a0\u5f3a",'
            '"strengths":["\u4f18\u52bf1","\u4f18\u52bf2"],'
            '"weaknesses":[{"category":"\u7c7b\u522b","avg_score":\u5206\u6570,'
            '"suggestion":"\u5efa\u8bae","resources":["\u8d44\u6e901"]}],'
            '"recommendations":["\u5efa\u8bae1","\u5efa\u8bae2"],'
            '"detailed_results":[{"question":"\u9898\u76ee","score":\u5206\u6570,'
            '"grade":"\u7b49\u7ea7","feedback":"\u53cd\u9988"}]}'
        )

        resp = ""
        if getattr(self.llm, "metered", False):
            resp = await self.llm.generate(prompt, system_prompt=SUMMARY_SYSTEM_PROMPT, user_id=user_id)
        elif hasattr(self.llm, 'generate'):
            resp = await self.llm.generate(prompt, system_prompt=SUMMARY_SYSTEM_PROMPT)
        elif hasattr(self.llm, 'invoke'):
            resp = self.llm.invoke(prompt, system_prompt=SUMMARY_SYSTEM_PROMPT)

        if not resp:  # None (quota denied) or "" -> fall back to rule summary
            return None

        try:
            start = resp.find('{')
            end = resp.rfind('}')
            if start >= 0 and end > start:
                data = json.loads(resp[start:end+1])
                data["total_score"] = avg_score
                data["total_questions"] = len(records)
                data.setdefault("strengths", self._find_strengths(records))
                data.setdefault("recommendations", [])
                data.setdefault("detailed_results", [])
                # 把每题的会员满分回答（来自 records）回填进 LLM 总结
                _ma_map = {
                    r.question: (r.evaluation.model_answer if r.evaluation else "")
                    for r in records
                }
                for _d in data.get("detailed_results", []):
                    _d["model_answer"] = _ma_map.get(_d.get("question", ""), "")
                return data
        except Exception as e:
            logger.warning(f"Failed to parse LLM summary: {e}")
        return None

    async def _build_recommendations(self, records: List, config: dict) -> List[str]:
        recs = []
        scores = [r.evaluation.total_score for r in records if r.evaluation]
        if scores and sum(scores) / len(scores) < 60:
            recs.append("建议系统复习基础知识，特别是底层原理和源码实现")
        recs.append("多准备可量化的生产数据来支撑回答")
        recs.append("练习用STAR法则组织回答结构")
        return recs

    def _suggest_topics(self, weak_areas: List[str]) -> List[str]:
        topic_map = {
            "JVM": ["JVM内存模型", "垃圾回收算法", "类加载机制"],
            "并发": ["Java并发编程", "AQS原理", "线程池调优"],
            "Spring": ["Spring IoC源码", "AOP实现原理", "事务管理"],
            "MySQL": ["索引优化", "SQL执行计划", "MVCC原理"],
            "Redis": ["Redis数据结构", "持久化策略", "集群方案"],
            "分布式": ["CAP理论", "分布式事务", "一致性协议"],
        }
        suggestions = []
        for area in weak_areas:
            for key, topics in topic_map.items():
                if key in area:
                    suggestions.extend(topics[:2])
        return list(set(suggestions))[:5] or topic_map["JVM"]

    def _empty_summary(self) -> Dict:
        return {
            "total_score": 0, "overall_grade": "无记录",
            "total_questions": 0, "weaknesses": [], "detailed_results": [],
            "strengths": [], "recommendations": [], "suggested_study": [],
        }
