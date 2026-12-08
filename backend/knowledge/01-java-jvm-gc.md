# Java JVM 与垃圾回收（GC）

## 请解释 JVM 内存模型
JVM 运行时数据区分为线程私有与线程共享两部分。
线程私有：程序计数器、Java 虚拟机栈、本地方法栈。
线程共享：堆（Heap）、方法区（JDK8 后为元空间 Metaspace）。
堆是对象实例分配的主要区域，也是 GC 的重点回收区域。

## 常见的垃圾回收算法有哪些？
1. 标记-清除（Mark-Sweep）：先标记存活对象，再清除未标记对象；会产生内存碎片。
2. 标记-整理（Mark-Compact）：标记后把存活对象向一端移动，消除碎片，但开销较大。
3. 复制（Copying）：把内存分为两块，每次只用一块，存活对象复制到另一块；实现简单、无碎片，但浪费一半空间（新生代 Eden/Survivor 即采用复制算法）。

## 分代回收理论
弱分代假说：绝大多数对象朝生夕灭。
堆分为新生代（Young）与老年代（Old）。
新生代使用复制算法（Minor GC，速度快）；老年代使用标记-整理/标记-清除（Major/Full GC，速度慢）。
对象在新生代经历多次 Minor GC 后仍存活会晋升到老年代。

## G1 收集器要点
G1 将堆划分为多个大小相等的 Region，可预测停顿时间模型（Pause Prediction Model）。
通过 remembered set 记录跨 Region 引用，避免全堆扫描。
Mixed GC 同时回收新生代和部分老年代 Region，优先回收垃圾多的 Region（Garbage First）。
