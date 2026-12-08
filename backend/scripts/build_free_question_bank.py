"""
Build the free-tier question bank (Phase 3.3).

Offline, deterministic, ZERO LLM cost. Produces a JSON bank consumed by
RuleEvaluator (3.1). This is a SEED bank: questions + reference answers are
generated from a curated Java P5/P6 topic knowledge base. Quality review of the
generated bank is a MANUAL task (Phase 3.6) — the script just produces the file
a human will inspect.

Run:
    python scripts/build_free_question_bank.py
    python scripts/build_free_question_bank.py --out data/free_question_bank.json

Output format (matches RuleEvaluator._load_bank):
    {
      "version": 1,
      "generated_at": "ISO-8601",
      "questions": [
        {"id": "java-0001", "tech": "Java", "level": "P5",
         "category": "JVM", "difficulty": "medium",
         "question": "...", "reference": "..."}
      ]
    }
"""

import argparse
import json
import os
import random
from datetime import datetime, timezone

# ─────────────────────────────────────────────────────────────────────────
# Curated Java P5/P6 topic knowledge base (SEED content, no LLM used).
# Each topic: a concise reference blurb + question angles.
# ─────────────────────────────────────────────────────────────────────────
TOPICS = {
    "JVM内存模型": {
        "reference": (
            "JVM 运行时数据区分为线程私有（程序计数器、Java 虚拟机栈、本地方法栈）"
            "和线程共享（堆、方法区/元空间）。栈存放局部变量表、操作数栈、动态链接、"
            "方法出口；堆存放对象实例，是 GC 主战场；方法区存放类元信息、常量、静态变量。"
            "栈帧随方法调用入栈出栈，溢出会抛 StackOverflowError；堆不足抛 OutOfMemoryError。"
        ),
        "questions": [
            "请描述 JVM 运行时数据区由哪几部分组成，各自存放什么数据？",
            "Java 虚拟机栈和堆的区别是什么？什么情况下会抛出 StackOverflowError？",
            "方法区（元空间）和永久代有什么区别？为什么 JDK8 用元空间替代永久代？",
        ],
    },
    "垃圾回收机制": {
        "reference": (
            "判断对象存活常用可达性分析（GC Roots 引用链），而非引用计数。常见 GC 算法："
            "标记-清除（有碎片）、标记-整理（无碎片但慢）、复制（高效但费空间）。"
            "分代收集把堆分为新生代（Eden+两个 Survivor）和老年代，新生代用复制算法，"
            "老年代用标记-整理。对象经历多次 Minor GC 后晋升老年代。"
        ),
        "questions": [
            "JVM 如何判断一个对象是否可以被回收？可达性分析相比引用计数有什么优势？",
            "简述标记-清除、标记-整理、复制三种 GC 算法的优缺点。",
            "什么是分代收集？新生代和老年代分别采用什么回收算法？",
        ],
    },
    "GC收集器": {
        "reference": (
            "Serial 单线程，适合客户端；Parallel（吞吐量优先）多线程回收；"
            "CMS 以最短停顿为目标，并发标记清除，但有浮动垃圾和碎片；"
            "G1 将堆划分为 Region，可预测停顿，整体标记-整理；"
            "ZGC 超低延迟（<10ms），基于染色指针和读屏障。"
        ),
        "questions": [
            "CMS 和 G1 收集器的主要区别是什么？各自的适用场景？",
            "ZGC 是如何做到亚 10 毫秒停顿的？它用到了哪些关键技术？",
            "如何根据业务特点（吞吐 vs 延迟）选择合适的 GC 收集器？",
        ],
    },
    "类加载机制": {
        "reference": (
            "类加载分加载、链接（验证、准备、解析）、初始化三步。双亲委派模型："
            "类加载器收到请求先委派给父加载器，父无法加载时才自己加载，保证安全与唯一性。"
            "破坏双亲委派的典型场景：SPI（线程上下文类加载器）、OSGi、Tomcat。"
        ),
        "questions": [
            "简述 Java 类从加载到可用的完整过程。",
            "什么是双亲委派模型？它解决了什么问题？",
            "什么场景下需要破坏双亲委派模型？举一个例子。",
        ],
    },
    "集合框架": {
        "reference": (
            "List（有序可重复）：ArrayList 基于数组，查询快增删慢；LinkedList 基于双向链表。"
            "Map：HashMap 数组+链表+红黑树（JDK8，链表超 8 转树），非线程安全；"
            "ConcurrentHashMap JDK8 用 CAS+synchronized 分段锁。Set 基于 Map 实现去重。"
        ),
        "questions": [
            "ArrayList 和 LinkedList 的区别？各自适合什么场景？",
            "HashMap 在 JDK7 和 JDK8 的实现有什么主要区别？为什么引入红黑树？",
            "ConcurrentHashMap 是如何保证线程安全的？和 Hashtable 有何不同？",
        ],
    },
    "HashMap原理": {
        "reference": (
            "HashMap 底层是数组（桶），通过 key 的 hash 高位扰动后取模定位桶。"
            "解决冲突用拉链法；JDK8 链表长度>8 且数组容量>=64 时转为红黑树，"
            "红黑树节点<6 退化为链表。扩容为 2 倍，触发条件是 size>capacity*loadFactor。"
        ),
        "questions": [
            "HashMap 的 put 流程是怎样的？如何计算元素应该放到哪个桶？",
            "为什么 HashMap 的容量必须是 2 的幂？扩容时如何重新散列？",
            "HashMap 为什么在 JDK8 引入红黑树？链表转树的条件是什么？",
        ],
    },
    "并发基础": {
        "reference": (
            "线程状态：新建、就绪、运行、阻塞、等待、计时等待、终止。"
            "synchronized 基于 monitor 锁，JDK6 后有无锁→偏向锁→轻量级锁→重量级锁的升级。"
            "volatile 保证可见性和禁止指令重排，但不保证原子性。"
        ),
        "questions": [
            "Java 线程有哪几种状态？状态之间如何转换？",
            "synchronized 和 volatile 的区别是什么？volatile 为什么不能保证原子性？",
            "synchronized 锁在 JDK6 之后做了哪些优化（锁升级过程）？",
        ],
    },
    "线程池": {
        "reference": (
            "ThreadPoolExecutor 七大参数：核心线程数、最大线程数、空闲存活时间、时间单位、"
            "工作队列、线程工厂、拒绝策略。提交任务时优先核心线程，再入队，再扩到最大，"
            "最后触发拒绝（AbortPolicy 抛异常、CallerRunsPolicy 调用者运行等）。"
            "Executors 的 Fixed/Cached 不推荐在生产使用，易 OOM 或线程爆炸。"
        ),
        "questions": [
            "ThreadPoolExecutor 的核心参数有哪些？提交一个任务后线程池如何处理？",
            "拒绝策略有哪几种？分别适用于什么场景？",
            "为什么不建议直接使用 Executors.newFixedThreadPool / newCachedThreadPool？",
        ],
    },
    "锁与AQS": {
        "reference": (
            "ReentrantLock 可重入、可公平、可中断，基于 AQS 的 state 与 CLH 等待队列实现。"
            "AQS 用 volatile state + CAS 维护同步状态，未获取锁的线程入队自旋/阻塞。"
            "读写锁 ReentrantReadWriteLock 允许多读单写。"
        ),
        "questions": [
            "ReentrantLock 和 synchronized 有什么区别？什么场景选哪个？",
            "简单说说 AQS 的原理，它是如何管理等待线程的？",
            "ReentrantReadWriteLock 的读写规则是什么？为什么读锁是共享的？",
        ],
    },
    "并发容器": {
        "reference": (
            "ConcurrentHashMap 分段/CAS+synchronized；CopyOnWriteArrayList 写时复制，"
            "读无锁适合读多写少；BlockingQueue（Array/Linked）用于生产者消费者；"
            "ConcurrentLinkedQueue 无锁 CAS 队列。"
        ),
        "questions": [
            "CopyOnWriteArrayList 的原理和适用场景？它有什么代价？",
            "BlockingQueue 在生产者-消费者模型里起到什么作用？常用实现有哪些？",
            "ConcurrentHashMap 和 Collections.synchronizedMap 在并发性能上差在哪？",
        ],
    },
    "JUC工具类": {
        "reference": (
            "CountDownLatch 递减门闩，await 等待计数归零；CyclicBarrier 可重用屏障；"
            "Semaphore 控制并发许可数；Future/CompletableFuture 用于异步编排。"
        ),
        "questions": [
            "CountDownLatch 和 CyclicBarrier 的区别是什么？",
            "Semaphore 有什么用？请举一个实际使用的例子。",
            "CompletableFuture 相比 Future 提供了哪些增强能力？",
        ],
    },
    "Spring IoC": {
        "reference": (
            "IoC 把对象创建与依赖管理交给容器；DI 是 IoC 的实现方式。Bean 生命周期："
            "实例化→属性填充→Aware→BeanPostProcessor 前置→初始化→后置→就绪→销毁。"
            "循环依赖通过三级缓存（singletonFactories）提前暴露半成品 Bean 解决。"
        ),
        "questions": [
            "什么是 IoC 和 DI？Spring 为什么要用它们？",
            "简述 Spring Bean 的生命周期。",
            "Spring 是如何解决单例 Bean 的循环依赖的？为什么构造器注入无法解决？",
        ],
    },
    "Spring AOP": {
        "reference": (
            "AOP 横向抽取横切逻辑，核心概念：切面、切点、通知、连接点、织入。"
            "JDK 动态代理（接口）和 CGLIB（子类）两种代理方式；"
            "通知类型：@Before/@After/@AfterReturning/@AfterThrowing/@Around。"
        ),
        "questions": [
            "Spring AOP 的动态代理有哪两种方式？分别适用于什么情况？",
            "Spring 的事务注解 @Transactional 底层是基于 AOP 实现的吗？为什么自调用会失效？",
            "请列举 Spring AOP 的几种通知类型及其执行顺序。",
        ],
    },
    "Spring事务": {
        "reference": (
            "事务传播行为：REQUIRED（默认，加入或新建）、REQUIRES_NEW（挂起当前新建）、"
            "NESTED（嵌套保存点）。隔离级别对应数据库：读未提交、读已提交、可重复读、串行化。"
            "Spring 事务基于 AOP+ThreadLocal 绑定连接，自调用不经过代理会失效。"
        ),
        "questions": [
            "Spring 事务的传播行为有哪些？REQUIRED 和 REQUIRES_NEW 的区别？",
            "为什么同一个类里方法互相调用会导致 @Transactional 失效？",
            "MySQL 的默认隔离级别是什么？Spring 事务隔离级别和它如何对应？",
        ],
    },
    "MySQL索引": {
        "reference": (
            "InnoDB 使用聚簇索引，主键即数据；二级索引叶子存主键。B+ 树高度低、叶子链表"
            "适合范围查询。索引最左前缀原则；覆盖索引可避免回表；索引下推减少回表。"
        ),
        "questions": [
            "为什么 MySQL 索引常用 B+ 树而不是 B 树或哈希？",
            "什么是聚簇索引和二级索引？回表是什么？",
            "什么是覆盖索引？最左前缀原则如何使用复合索引？",
        ],
    },
    "MySQL事务与锁": {
        "reference": (
            "事务 ACID：原子性（undo log）、一致性、隔离性（锁+MVCC）、持久性（redo log）。"
            "MVCC 通过 undo log 版本链 + ReadView 实现快照读。行锁基于索引，"
            "间隙锁防止幻读；死锁因加锁顺序不一致。"
        ),
        "questions": [
            "MySQL 是如何实现 MVCC 多版本并发控制的？",
            "脏读、不可重复读、幻读分别是什么？各由哪个隔离级别解决？",
            "MySQL 什么情况下会死锁？如何避免和排查？",
        ],
    },
    "MySQL优化": {
        "reference": (
            "慢查询用慢日志 + EXPLAIN 分析；关注 type（const/ref/range/index/all）、"
            "key、rows、Extra（Using filesort/index）。优化手段：加索引、避免 SELECT *、"
            "减少隐式转换、分页深翻用游标、分库分表。"
        ),
        "questions": [
            "如何通过 EXPLAIN 判断一条 SQL 是否需要优化？重点看哪些字段？",
            "慢查询通常如何定位和优化？",
            "深分页（LIMIT 100000,10）为什么慢？有哪些优化方案？",
        ],
    },
    "Redis数据结构": {
        "reference": (
            "String（计数器/缓存）、Hash（对象）、List（队列）、Set（去重）、"
            "ZSet（排行榜，跳表实现）、Bitmap、HyperLogLog、Geo。底层用 SDS、"
            "ziplist/listpack、skiplist、intset 等编码按数据量切换。"
        ),
        "questions": [
            "Redis 的 ZSet 底层是怎么实现的？为什么能支持范围排名？",
            "Redis 的 String 和 Hash 分别适合缓存什么类型的数据？",
            "HyperLogLog 和 Bitmap 各自适合解决什么统计问题？",
        ],
    },
    "Redis持久化": {
        "reference": (
            "RDB 快照，恢复快、体积小但有数据丢失窗口；AOF 追加命令，数据更安全但文件大，"
            "提供 always/everysec/no 刷盘策略；Redis 4.0+ 支持混合持久化。生产常用"
            "AOF everysec + 定期 RDB。"
        ),
        "questions": [
            "RDB 和 AOF 两种持久化方式各自的优缺点？",
            "Redis 宕机后如何恢复数据？混合持久化解决了什么问题？",
            "AOF 的 always / everysec / no 三种策略在性能和安全性上如何权衡？",
        ],
    },
    "Redis高可用": {
        "reference": (
            "主从复制异步，主写从读；哨兵（Sentinel）监控并实现自动故障转移；"
            "Cluster 分 16384 个槽做数据分片，支持水平扩展；缓存击穿/穿透/雪崩分别用"
            "互斥重建、布隆过滤器、随机过期时间应对。"
        ),
        "questions": [
            "Redis 哨兵和 Cluster 模式分别解决什么问题？",
            "缓存穿透、击穿、雪崩的区别是什么？各怎么解决？",
            "什么是缓存与数据库双写一致性问题？如何尽量保证一致？",
        ],
    },
    "网络TCP": {
        "reference": (
            "TCP 三次握手建立连接、四次挥手断开；可靠传输靠序列号、确认、超时重传、"
            "滑动窗口（流量控制）、拥塞控制（慢启动、拥塞避免、快重传）。TIME_WAIT "
            "保证最后 ACK 可达并等待旧报文消失。"
        ),
        "questions": [
            "为什么 TCP 建立连接是三次握手而不是两次？",
            "TIME_WAIT 状态的作用是什么？过多会有什么问题？",
            "TCP 的流量控制和拥塞控制有什么区别？",
        ],
    },
    "HTTP": {
        "reference": (
            "HTTP 是无状态应用层协议；HTTP/1.1 默认长连接、管线化；"
            "HTTP/2 多路复用、头部压缩、服务端推送；HTTPS = HTTP + TLS，"
            "通过非对称加密交换密钥、对称加密传数据。常见状态码：2xx 成功、"
            "3xx 重定向、4xx 客户端错误、5xx 服务端错误。"
        ),
        "questions": [
            "HTTP/1.1、HTTP/2、HTTP/3 的主要区别是什么？",
            "HTTPS 的握手过程是怎样的？为什么既要对称又要非对称加密？",
            "301、302、304 状态码分别代表什么？",
        ],
    },
    "设计模式": {
        "reference": (
            "创建型：单例、工厂、建造者；结构型：代理、装饰器、适配器；"
            "行为型：策略、观察者、模板方法。单例需注意双重检查锁 + volatile；"
            "IOC 容器大量使用工厂和单例；AOP 使用代理模式。"
        ),
        "questions": [
            "你最常用的设计模式有哪些？各解决了什么问题？",
            "单例模式在多线程下如何保证安全？为什么要用 volatile？",
            "代理模式和装饰器模式的区别是什么？",
        ],
    },
    "分布式缓存与Session": {
        "reference": (
            "分布式下 Session 不能存本地内存，常用 Redis 集中存储或 JWT 无状态令牌。"
            "接口幂等可用唯一请求号 + 去重表或 Redis 分布式锁实现。"
        ),
        "questions": [
            "集群部署时用户 Session 如何处理才能保持一致？",
            "如何保证接口的幂等性？常用的方案有哪些？",
            "JWT 和 Session+Cookie 在分布式鉴权上各有什么取舍？",
        ],
    },
    "消息队列": {
        "reference": (
            "MQ 解耦、异步、削峰。消息可靠性靠生产者确认、Broker 持久化、消费者"
            "手动 ACK。重复消费用幂等处理；顺序消息需单队列单消费线程；"
            "削峰填谷缓解瞬时流量冲击。"
        ),
        "questions": [
            "消息队列能解决什么问题？为什么能削峰填谷？",
            "如何保证消息不丢失？如何避免重复消费？",
            "如果要求消息严格有序，Kafka/RocketMQ 应该怎么设计？",
        ],
    },
    "微服务": {
        "reference": (
            "微服务按业务能力拆分，独立部署；带来分布式事务、服务发现、配置中心、"
            "链路追踪等新问题。网关统一入口做鉴权限流；注册中心（如 Nacos）做服务发现；"
            "RPC 用 gRPC/Dubbo，REST 用 OpenFeign。"
        ),
        "questions": [
            "微服务相比单体架构有什么优缺点？",
            "服务注册与发现解决了什么问题？",
            "微服务下分布式事务有哪些常见解决方案？",
        ],
    },
    "高并发设计": {
        "reference": (
            "高并发常用手段：缓存（Redis）、异步（MQ）、分库分表、读写分离、"
            "限流（令牌桶/漏桶）、降级、熔断（如 Sentinel/Hystrix）。"
            "整体思路是减少 DB 压力、缩短关键路径、保护核心链路。"
        ),
        "questions": [
            "设计一个高并发秒杀系统，你会从哪些方面考虑？",
            "限流、降级、熔断分别解决什么问题？它们之间有什么关系？",
            "读写分离和分库分表分别解决了什么瓶颈？",
        ],
    },
}


def build_bank(seed: int = 42) -> dict:
    """Expand the curated TOPICS into a flat question list (~100 entries)."""
    random.seed(seed)
    questions = []
    idx = 0
    levels = ["P5", "P6"]
    difficulties = ["easy", "medium", "hard"]
    for topic, info in TOPICS.items():
        ref = info["reference"]
        for q in info["questions"]:
            idx += 1
            questions.append({
                "id": f"java-{idx:04d}",
                "tech": "Java",
                "level": random.choice(levels),
                "category": topic,
                "difficulty": random.choice(difficulties),
                "question": q,
                "reference": ref,
            })
    return {
        "version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "count": len(questions),
        "questions": questions,
    }


def main():
    parser = argparse.ArgumentParser(description="Build free-tier question bank")
    default_out = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "data", "free_question_bank.json",
    )
    parser.add_argument("--out", default=default_out, help="output JSON path")
    parser.add_argument("--seed", type=int, default=42, help="deterministic seed")
    args = parser.parse_args()

    bank = build_bank(seed=args.seed)

    out_dir = os.path.dirname(args.out)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(bank, f, ensure_ascii=False, indent=2)

    print(f"[build_free_question_bank] wrote {bank['count']} questions -> {args.out}")


if __name__ == "__main__":
    main()
