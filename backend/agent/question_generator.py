"""
Question Generator: RAG + DeepSeek driven dynamic interview question generation.
"""

import json
import logging
from typing import List, Dict, Any, Optional
from rag.retriever import Retriever

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "你是一位有10年经验的资深技术面试官，曾在一线互联网公司负责技术面试。"
    "你善于根据候选人级别出题，题目从基础到架构设计逐步深入，"
    "注重考察候选人的实际项目经验和深度思考能力。"
    "输出使用简体中文，语气自然、像真人面试官，避免生硬书面腔；表达简洁到位，不堆砌套话。"
    "技术专名（如 Redis、JVM、GC、MySQL、Kafka、Docker、Kubernetes、gRPC 等）一律保留英文原文，不要音译或翻译。"
)


class QuestionGenerator:
    def __init__(self, retriever: Retriever, llm_client=None):
        self.retriever = retriever
        self.llm = llm_client

    async def generate_questions(
        self,
        tech_stack: List[str],
        level: str = "P6",
        count: int = 5,
        user_id: Optional[str] = None,
        user_material: str = "",
        knowledge_source: str = "rag_only",
        user_questions: Optional[List[str]] = None,
    ) -> List[Dict[str, Any]]:
        """Generate interview questions based on tech stack and level.

        knowledge_source:
          - "rag_only"   : 仅用语料库 RAG（默认，原有行为）
          - "my_material": 仅用候选人提供的背景资料出题
          - "both"       : 语料库 + 候选人资料结合

        user_questions: 用户自定义的原始题目（每行/每条一道）。若存在，则
          优先排在前面（去重、截断到 count 道），剩余名额由 RAG 生成补足，
          实现"自定义 + 知识库"混合出题。
        """
        # Guard: an empty tech_stack must never crash (ZeroDivisionError on
        # `count // len(tech_stack)`) and must never yield zero questions.
        # Fall back to a default domain so callers always get a usable set.
        if not tech_stack:
            tech_stack = ["Java"]
        questions = []

        # ── 用户自定义题目优先 ──
        custom = []
        if user_questions:
            seen = set()
            for q in user_questions:
                q = (q or "").strip()
                if q and q not in seen:
                    seen.add(q)
                    custom.append(q)
        custom = custom[:count]
        for q in custom:
            questions.append({
                "question": q,
                "category": "自定义",
                "difficulty": "medium",
                "reference_answer": "",   # 下方统一补参考答案
            })

        # ── 剩余名额由 RAG 生成补足 ──
        remaining = max(0, count - len(questions))
        if remaining > 0:
            targets_per_tech = max(1, remaining // len(tech_stack))
            for tech in tech_stack:
                tech_questions = await self._generate_for_tech(
                    tech, level, targets_per_tech,
                    user_id=user_id, user_material=user_material,
                    knowledge_source=knowledge_source,
                )
                questions.extend(tech_questions)

            # If still not enough, fill with cross-topic questions
            if len(questions) < count:
                extra = await self._generate_cross_topic(level, count - len(questions))
                questions.extend(extra)

        questions = questions[:count]

        # ── 为缺少参考答案的题目（含用户自定义题）补参考答案 ──
        if self.llm:
            for q in questions:
                if not q.get("reference_answer"):
                    ctx = self._retrieve_ctx_for_question(q["question"]) if self.retriever else ""
                    q["reference_answer"] = self._generate_reference_answer(q["question"], ctx)

        return questions

    def _retrieve_ctx_for_question(self, question: str) -> str:
        """为某道题检索 RAG 上下文，用于生成参考答案（失败返回空）。"""
        if not self.retriever:
            return ""
        try:
            return self.retriever.retrieve_context(
                question, top_k=3, interview_id="user_q_ref"
            )
        except Exception:
            return ""

    async def _generate_for_tech(self, tech: str, level: str, count: int,
                                 user_id: Optional[str] = None,
                                 user_material: str = "",
                                 knowledge_source: str = "rag_only") -> List[Dict]:
        """Generate questions for a specific tech area using RAG and/or user material."""
        # Map tech name to domain folder
        tech_domain_map = {
            "Java": "01-language-runtime", "JVM": "01-language-runtime",
            "Go": "01-language-runtime", "Python": "01-language-runtime",
            "Spring": "02-framework", "MySQL": "03-data-middleware",
            "Redis": "03-data-middleware", "Kafka": "03-data-middleware",
            "Elasticsearch": "03-data-middleware", "Docker": "04-infrastructure",
            "Kubernetes": "04-infrastructure", "分布式": "05-architecture",
            "System Design": "05-architecture", "DDD": "05-architecture",
            "AI": "10-ai-ml", "Network": "04-infrastructure",
            "Algorithm": "01-language-runtime",
        }

        use_rag = knowledge_source in ("rag_only", "both")
        use_material = bool(user_material and user_material.strip()) and knowledge_source in ("my_material", "both")

        domain_id = tech_domain_map.get(tech, "")
        filters = {"domain_id": domain_id} if domain_id else None

        # RAG search for knowledge in this tech area (if retriever available)
        context = ""
        if use_rag and self.retriever:
            context = self.retriever.retrieve_context(
                f"{tech} {level} 核心知识点",
                top_k=5,
                filters=filters,
                interview_id="question_gen",
            )

        material_block = ""
        if use_material:
            material_block = f"\n【候选人提供的背景资料】\n{user_material.strip()}\n"

        # Build LLM prompt for question generation
        prompt = self._build_question_prompt(tech, level, count, context, material_block)

        if self.llm:
            response = await self._call_llm(prompt, user_id=user_id)
            # Metered client returns None when quota is denied -> free/rule path.
            if response is None:
                return self._fallback_questions(tech, level)[:count]
            questions = self._parse_questions(response, tech)
            # 为每个问题生成参考答案（基于 RAG 上下文 + 候选人资料）
            ref_ctx = (context or "") + (material_block or "")
            for q in questions:
                if not q.get("reference_answer"):
                    q["reference_answer"] = self._generate_reference_answer(q["question"], ref_ctx)
            return questions
        else:
            return self._fallback_questions(tech, level)[:count]

    def _build_question_prompt(self, tech: str, level: str, count: int, context: str, material: str = "") -> str:
        difficulty_guide = {
            "P5": "基础概念定义和简单使用场景，考察对核心知识的理解程度",
            "P6": "原理理解和常见生产场景应用，要求能结合实际项目经验",
            "P7": "源码深入、性能调优、架构设计权衡，需要有实际调优和故障排查经验",
            "Staff": "跨系统架构决策、容量规划、多活容灾、团队技术战略，考察全局视野",
        }
        diff = difficulty_guide.get(level, "原理理解和应用")
        context_section = f"\n【知识库参考内容】\n{context[:3000]}\n" if context else ""
        # 候选人提供了背景资料时，出题围绕其背景量身定制
        material_rule = (
            "5. 围绕候选人提供的【背景资料】量身出题：聚焦其提到的技术栈、项目经历与能力短板，"
            "优先考察资料中出现的真实场景，不要问与资料明显无关的内容\n"
        ) if material else ""
        return (
            f"请为{level}级别的{tech}岗位生成{count}道面试题。\n\n"
            f"难度要求：{diff}\n\n"
            f"出题规则：\n"
            f"1. 题目逐步深入，从基础概念到场景设计/架构决策\n"
            f"2. 每道题独立、不重复，覆盖不同知识点\n"
            f"3. 使用口语化表达，像真人面试官提问\n"
            f"4. 每题附上简明参考答案要点（2-3句关键要点）\n"
            f"{material_rule}"
            f"{context_section}"
            f"{material}\n"
            f"请严格返回JSON数组，格式如下（不要添加其他文字）：\n"
            '[{"question":"面试题内容","difficulty":"easy/medium/hard","category":"' + tech + r'","reference_answer":"参考答案要点"}]'
        )

    async def _call_llm(self, prompt: str, user_id: Optional[str] = None) -> Optional[str]:
        try:
            if getattr(self.llm, "metered", False):
                resp = await self.llm.generate(prompt, system_prompt=SYSTEM_PROMPT, user_id=user_id)
                return resp  # may be None when quota denied
            if hasattr(self.llm, 'generate'):
                resp = await self.llm.generate(prompt, system_prompt=SYSTEM_PROMPT)
                return str(resp)
            elif hasattr(self.llm, 'chat'):
                resp = await self.llm.chat(prompt, system_prompt=SYSTEM_PROMPT)
                return str(resp)
            else:
                resp = self.llm(prompt)
                if hasattr(resp, '__await__'):
                    resp = await resp
                return str(resp)
        except Exception as e:
            logger.warning(f"LLM call failed: {e}")
            return "[]"

    def _parse_questions(self, response: str, tech: str) -> List[Dict]:
        import json, re
        try:
            # Find the first opening bracket and last closing bracket for more robust parsing
            start = response.find('[')
            end = response.rfind(']')
            if start >= 0 and end > start:
                json_str = response[start:end+1]
                questions = json.loads(json_str)
                # 如果解析结果是空数组，回退到预设问题
                if not questions:
                    return self._fallback_questions(tech, "P6")[:2]
                for q in questions:
                    q.setdefault("category", tech)
                    q.setdefault("difficulty", "medium")
                    q.setdefault("reference_answer", "")
                return questions
        except Exception:
            pass
        return self._fallback_questions(tech, "P6")[:2]

    def _generate_reference_answer(self, question: str, context: str) -> str:
        """基于RAG上下文为问题生成参考答案要点。"""
        if not context:
            return "暂无参考答案，建议结合官方文档和实际项目经验回答。"
        # 取上下文前500字作为简要参考
        return f"参考要点：{context[:400]}..." if len(context) > 400 else context

    def _fallback_questions(self, tech: str, level: str) -> List[Dict]:
        """Fallback hardcoded questions when LLM is unavailable."""
        templates = {
            "Java": [
                {"question": f"请解释Java的内存模型和垃圾回收机制", "category": "Java", "difficulty": "hard", "reference_answer": "Java内存模型分为堆和栈，堆用于存放对象实例，栈用于存放局部变量和方法调用。GC主要分为年轻代（Minor GC）和老年代（Major GC），常见收集器有Parallel、CMS、G1等。"},
                {"question": f"请分析Java并发编程中的锁机制和线程安全策略", "category": "Java", "difficulty": "hard", "reference_answer": "Java锁机制包括synchronized关键字、ReentrantLock、读写锁等。线程安全策略包括不可变对象、线程封闭、锁保护共享变量等。"},
                {"question": f"请解释Java集合框架的设计原理和常用实现类", "category": "Java", "difficulty": "medium", "reference_answer": "Java集合框架分为List、Set、Map三大类。ArrayList基于动态数组，LinkedList基于双向链表，HashMap基于哈希表+链表/红黑树。"},
            ],
            "JVM": [
                {"question": f"请分析G1收集器的工作原理和Region分区策略", "category": "JVM", "difficulty": "hard", "reference_answer": "G1将堆划分为多个大小相等的Region，通过标记-整理算法避免内存碎片。支持可预测的停顿时间，适合大堆内存场景。"},
                {"question": f"请解释JVM类加载机制和双亲委派模型", "category": "JVM", "difficulty": "medium", "reference_answer": "类加载分为加载、验证、准备、解析、初始化五个阶段。双亲委派模型保证核心类库安全，防止重复加载。"},
            ],
            "Spring": [
                {"question": f"请分析Spring IoC容器的实现原理和Bean生命周期", "category": "Spring", "difficulty": "hard", "reference_answer": "IoC容器通过BeanFactory和ApplicationContext实现，Bean生命周期包括实例化、属性赋值、初始化、销毁四个阶段，支持init-method和destroy-method配置。"},
                {"question": f"请解释Spring事务管理的实现和传播行为", "category": "Spring", "difficulty": "medium", "reference_answer": "Spring事务通过AOP实现，支持声明式和编程式事务。传播行为包括REQUIRED、REQUIRES_NEW、SUPPORTS等7种。"},
            ],
            "MySQL": [
                {"question": f"请分析MySQL索引结构和查询优化策略", "category": "MySQL", "difficulty": "hard", "reference_answer": "MySQL默认使用B+树索引，InnoDB聚簇索引叶子节点存储完整数据行。查询优化策略包括覆盖索引、索引下推、合理设计联合索引等。"},
                {"question": f"请解释MySQL事务隔离级别和MVCC实现", "category": "MySQL", "difficulty": "hard", "reference_answer": "MySQL支持READ UNCOMMITTED、READ COMMITTED、REPEATABLE READ（默认）、SERIALIZABLE四级隔离级别。MVCC通过undo log和Read View实现非锁定一致性读。"},
            ],
            "Redis": [
                {"question": f"请设计一个高可用的分布式缓存系统", "category": "Redis", "difficulty": "hard", "reference_answer": "高可用Redis方案包括主从复制+哨兵机制，或Redis Cluster集群模式。需要考虑缓存穿透、击穿、雪崩问题，常用布隆过滤器、互斥锁、随机过期时间等方案。"},
                {"question": f"请解释Redis数据结构和持久化机制", "category": "Redis", "difficulty": "medium", "reference_answer": "Redis支持String、Hash、List、Set、ZSet等数据结构。持久化包括RDB（快照）和AOF（追加日志）两种方式，可混合使用。"},
            ],
            "System Design": [
                {"question": f"请设计一个秒杀系统的高并发解决方案", "category": "System Design", "difficulty": "hard", "reference_answer": "秒杀系统设计要点：流量削峰（消息队列）、缓存预热、限流降级、异步处理、数据库乐观锁/分布式锁防止超卖。"},
                {"question": f"请设计一个支持亿级用户的分布式消息队列", "category": "System Design", "difficulty": "hard", "reference_answer": "分布式消息队列设计要点：分区（Partition）实现并行消费、副本（Replica）保证高可用、零拷贝提升吞吐量、批量消费提升性能。"},
            ],
            "分布式": [
                {"question": f"请解释分布式系统的CAP理论和BASE理论", "category": "Distributed", "difficulty": "hard", "reference_answer": "CAP理论指出分布式系统无法同时满足一致性、可用性、分区容错性。BASE理论是对CAP的权衡，包括基本可用、软状态、最终一致性。"},
                {"question": f"请分析分布式事务的解决方案和适用场景", "category": "Distributed", "difficulty": "hard", "reference_answer": "分布式事务方案：2PC（强一致但性能差）、TCC（补偿型）、SAGA（长事务）、本地消息表（最终一致）、MQ事务消息（RocketMQ）。"},
            ],
            "Kafka": [
                {"question": f"请解释Kafka的架构设计和消息存储机制", "category": "Kafka", "difficulty": "hard", "reference_answer": "Kafka采用发布-订阅模型，通过Topic分区实现并行消费，消息持久化到磁盘并通过零拷贝技术提升性能。副本机制保证高可用。"},
                {"question": f"请分析Kafka的高可用和消息可靠性保证", "category": "Kafka", "difficulty": "hard", "reference_answer": "Kafka通过副本（Replica）和ISR机制保证高可用。消息可靠性可通过acks=all、开启重试、开启幂等性等方式保证。"},
            ],
        }
        level_filter = {
            "P5": "medium", "P6": "medium", "P7": "hard", "Staff": "hard"
        }
        target_diff = level_filter.get(level, "medium")
        qs = templates.get(tech, [
            {"question": f"请介绍你在{tech}领域的核心能力", "category": tech, "difficulty": "medium", "reference_answer": f"请结合{tech}的实际项目经验，描述核心技能点和解决的关键问题。"},
            {"question": f"请描述一个{tech}相关的复杂问题解决经历", "category": tech, "difficulty": "hard", "reference_answer": f"建议使用STAR法则描述{tech}相关的复杂问题：情境、任务、行动、结果。"},
        ])
        # Sort: prefer matching difficulty level
        qs.sort(key=lambda q: 0 if q["difficulty"] == target_diff else 1)
        return qs

    async def _generate_cross_topic(self, level: str, count: int) -> List[Dict]:
        cross = [
            {
                "question": f"请描述一个你主导的跨团队技术项目",
                "category": "Leadership",
                "difficulty": "hard",
                "reference_answer": "建议使用STAR法则描述项目：Situation（项目背景和目标）、Task（你的职责和任务）、Action（采取的技术方案和行动）、Result（量化成果，如性能提升XX%、成本降低XX万）。突出跨团队协调、技术决策和风险控制能力。"
            },
            {
                "question": f"如何做技术方案评审和技术债管理？",
                "category": "Engineering",
                "difficulty": "medium",
                "reference_answer": "技术方案评审应关注：业务价值、技术可行性、风险评估、资源成本、可维护性。技术债管理需要建立识别、评估、偿还的闭环机制，定期重构，避免债务累积。"
            },
            {
                "question": f"请分享一个生产故障的处理过程和复盘",
                "category": "Quality",
                "difficulty": "hard",
                "reference_answer": "生产故障处理遵循止血→定位→修复→复盘流程。复盘使用5 Whys方法找出根因，建立监控告警、应急预案、混沌工程等防御体系，避免同类故障再次发生。"
            },
        ]
        return cross[:count]
