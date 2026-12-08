# Java 并发与线程池

## 线程池的核心参数有哪些？
`ThreadPoolExecutor(corePoolSize, maximumPoolSize, keepAliveTime, workQueue, threadFactory, handler)`
- corePoolSize：核心线程数，常驻。
- maximumPoolSize：最大线程数。
- keepAliveTime：非核心线程空闲存活时间。
- workQueue：任务阻塞队列（ArrayBlockingQueue / LinkedBlockingQueue / SynchronousQueue）。
- handler：拒绝策略（AbortPolicy / CallerRunsPolicy / DiscardPolicy / DiscardOldestPolicy）。

## 任务提交后的执行流程
1. 线程数 < corePoolSize，直接创建核心线程执行。
2. 核心线程满，任务入队列。
3. 队列满且线程数 < maximumPoolSize，创建非核心线程。
4. 线程数达上限且队列满，触发拒绝策略。

## 为什么不建议用 Executors 快速创建线程池？
`newFixedThreadPool` / `newSingleThreadExecutor` 使用无界队列，可能堆积大量任务导致 OOM；
`newCachedThreadPool` 最大线程数为 Integer.MAX_VALUE，可能创建过多线程耗尽资源。
生产推荐手动 new ThreadPoolExecutor 并显式指定队列容量与拒绝策略。

## synchronized 与 ReentrantLock 区别
synchronized 是 JVM 内置关键字，自动加锁释放，非公平；
ReentrantLock 是 API 层面锁，支持可中断、公平/非公平可选、多条件变量（Condition）、尝试获取锁（tryLock）。
