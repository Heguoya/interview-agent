"""
ASR Service: speech-to-text.
Supports two backends:
1. Local: faster-whisper (offline)
2. Cloud: 阿里云通义千问Paraformer (online, requires DASHSCOPE_API_KEY)
"""

import tempfile
import os
import asyncio
import threading
import httpx
import json

_whisper_model = None
_whisper_lock = threading.Lock()
_dashscope_api_key = None


def _to_simplified(text: str) -> str:
    """将识别结果中的繁体中文统一转为简体中文。

    whisper / Paraformer 对真实人声常输出繁体，这里在 ASR 出口做一层
    繁→简归一，保证 Web 与小程序拿到的文本都是简体中文。无 hanziconv
    依赖时原样返回，不阻断主流程。
    """
    if not text:
        return text
    try:
        from hanziconv import HanziConv
        return HanziConv.toSimplified(text)
    except Exception:
        return text


# 技术专名词表:音译中文字 -> 规范英文。覆盖面试常见后端/中间件术语。
# 仅做子串替换(按键长降序,避免短词误伤长词),无外部依赖、可随时扩充。
# 这是本地 whisper tiny 中文模型把英文专名音译(如 Redis->雷迪斯)的兜底修正。
_TECH_TERM_GLOSSARY = {
    # Redis
    "雷迪丝": "Redis", "雷迪斯": "Redis", "瑞迪丝": "Redis", "瑞迪斯": "Redis",
    # JVM
    "杰夫艾姆": "JVM", "杰维姆": "JVM",
    # Kafka(亦是作家名,但本应用为技术语境,保留)
    "卡夫卡": "Kafka",
    # Nginx
    "引擎克斯": "Nginx", "恩静克斯": "Nginx",
    # Docker
    "多克尔": "Docker",
    # Kubernetes
    "库伯奈特斯": "Kubernetes", "库贝内特斯": "Kubernetes",
    # MongoDB
    "蒙戈DB": "MongoDB", "芒果DB": "MongoDB",
    # RabbitMQ
    "拉比MQ": "RabbitMQ", "拉比特MQ": "RabbitMQ",
    # MySQL
    "麦搜": "MySQL", "买搜": "MySQL",
    # gRPC
    "杰RPC": "gRPC", "格RPC": "gRPC",
}


def _restore_tech_terms(text: str) -> str:
    """将识别结果里被音译的中文专名还原为规范英文(如 雷迪斯->Redis)。

    在繁->简转换之后执行。按键长降序替换,避免短音译词误伤长词(如
    '蒙戈' 不单独替换以免误伤 '蒙戈DB')。无外部依赖,可随词表扩充。
    """
    if not text:
        return text
    for zh in sorted(_TECH_TERM_GLOSSARY, key=len, reverse=True):
        en = _TECH_TERM_GLOSSARY[zh]
        if zh in text:
            text = text.replace(zh, en)
    return text


# 中文技术专名「音近/形近」误识别兜底修正(面试语境)。
# 解决 whisper tiny / Paraformer 把专业中文词听成常见词的问题,
# 例如 逃逸分析 -> 陶艺分歧、线程池 -> 县城池、幂等 -> 密等。
# 仅收录 2 字及以上、且「误识串」本身不是日常用语的条目,以规避把
# 正常词错改(如「县城」「事物」「一直」等均刻意不收录)。按键长降序替换。
_TECH_TERM_CORRECTIONS = {
    # 逃逸分析 / JVM 优化
    "陶艺分歧": "逃逸分析", "桃艺分歧": "逃逸分析", "淘艺分歧": "逃逸分析",
    "逃遇分析": "逃逸分析", "逃役分析": "逃逸分析", "桃艺分析": "逃逸分析",
    "情解": "请解释", "揭口": "接口", "揭示": "解释",
    "方法内连": "方法内联", "方法内链": "方法内联",
    "锁消陈": "锁消除", "锁消除": "锁消除",
    # 线程 / 线程池
    "县城池": "线程池", "线城池": "线程池", "线称池": "线程池",
    "线称": "线程", "线称安全": "线程安全",
    "现程值": "线程池", "现程持": "线程池", "现成池": "线程池",
    "现程池": "线程池", "现城池": "线程池", "现成持": "线程池",
    # 数据结构 / 算法
    "B加树": "B+树", "B加数": "B+树", "B佳树": "B+树",
    "红黑树": "红黑树", "平衡二叉数": "平衡二叉树", "平衡二叉术": "平衡二叉树",
    "哈希": "哈希", "哈西": "哈希", "哈稀": "哈希",
    # 并发 / 锁
    "密等": "幂等", "密帝": "幂等", "嘧等": "幂等",
    "死琐": "死锁", "死索": "死锁", "死所": "死锁",
    "乐观所": "乐观锁", "悲观所": "悲观锁", "自旋所": "自旋锁",
    "行所": "行锁", "表所": "表锁", "间隙所": "间隙锁", "互斥所": "互斥锁",
    "并法": "并发", "并放": "并发", "阻赛": "阻塞", "阻色": "阻塞",
    "队里": "队列", "队例": "队列", "消息队里": "消息队列",
    # 垃圾回收 / JVM 内存
    "拉机回收": "垃圾回收", "拉机回首": "垃圾回收", "标记清处": "标记清除",
    "标记整里": "标记整理", "复制算发": "复制算法", "分袋": "分代",
    "分带": "分代", "年轻袋": "年轻代", "老年袋": "老年代",
    "持久袋": "持久代", "元空见": "元空间", "类加裁": "类加载",
    "双亲委培": "双亲委派", "双亲未派": "双亲委派",
    "堆外内存": "堆外内存", "反设": "反射", "反色": "反射",
    "序例化": "序列化", "序利化": "序列化", "反序例化": "反序列化",
    # 缓存 / 高并发三板斧
    "缓寸": "缓存", "缓存": "缓存", "击川": "击穿", "穿头": "穿透",
    "线流": "限流", "容断": "熔断", "降机": "降级", "雪崩": "雪崩",
    # 数据库 / 事务
    "所引": "索引", "锁引": "索引", "脏独": "脏读", "幻独": "幻读",
    "隔离机别": "隔离级别", "不可重读": "不可重复读",
    "攻能": "功能", "攻能性": "功能性",
    # 分布式 / 中间件
    "分部署": "分布式", "分不发": "分布式", "中间键": "中间件",
    "消息中间键": "消息中间件", "一致星": "一致性", "一志性": "一致性",
    "可用星": "可用性", "吞吐": "吞吐", "通土量": "吞吐量",
    "延尺": "延迟", "烟迟": "延迟",
    # 常见英文专名(音译中文 -> 规范英文,与上方 glossary 互补,覆盖本地无 API key 路径)
    "斯泼润": "Spring", "斯普润": "Spring", "斯泼润布特": "SpringBoot",
    "沃提尔": "volatile", "我提尔": "volatile",
    "新科莱兹": "synchronized", "辛可来兹": "synchronized",
    "斯瑞德漏可": "ThreadLocal", "杰夫艾姆": "JVM", "积C": "GC",
    "麦搜": "MySQL", "卡夫卡": "Kafka", "多克尔": "Docker",
    "库伯奈特斯": "Kubernetes", "库贝内特斯": "Kubernetes",
    "恩静克斯": "Nginx", "引擎克斯": "Nginx",
    "雷迪丝": "Redis", "雷迪斯": "Redis", "瑞迪丝": "Redis", "瑞迪斯": "Redis",
    "蒙戈DB": "MongoDB", "芒果DB": "MongoDB",
    "拉比MQ": "RabbitMQ", "拉比特MQ": "RabbitMQ",
    "杰RPC": "gRPC", "格RPC": "gRPC",
}


def _correct_tech_terms(text: str) -> str:
    """中文技术专名误识别兜底修正(音近/形近)。

    在繁->简、英文专名还原之后执行。仅在命中已知「误识串」时替换,
    未命中原样返回,因此不会污染正常文本。按键长降序,避免短词误伤长词。
    """
    if not text:
        return text
    for wrong in sorted(_TECH_TERM_CORRECTIONS, key=len, reverse=True):
        right = _TECH_TERM_CORRECTIONS[wrong]
        if wrong in text:
            text = text.replace(wrong, right)
    return text


def _get_dashscope_api_key():
    """Get DASHSCOPE_API_KEY from environment."""
    global _dashscope_api_key
    if _dashscope_api_key is None:
        _dashscope_api_key = os.environ.get('DASHSCOPE_API_KEY', '')
    return _dashscope_api_key


async def transcribe_dashscope(audio_bytes: bytes, language: str = "zh") -> str:
    """Transcribe using Alibaba Cloud Dashscope Paraformer API."""
    api_key = _get_dashscope_api_key()
    if not api_key:
        return "[DASHSCOPE_API_KEY 未设置，请配置环境变量]"

    # Determine content type based on file format
    content_type = "audio/wav"
    if audio_bytes[:4] == b"RIFF":
        content_type = "audio/wav"
    elif audio_bytes[:3] == b"ID3" or audio_bytes[:2] == b"\xff\xfb":
        content_type = "audio/mpeg"
    elif audio_bytes[:4] == b"OggS":
        content_type = "audio/ogg"
    elif len(audio_bytes) > 4 and audio_bytes[4:8] == b"ftyp":
        content_type = "audio/mp4"
    else:
        content_type = "audio/webm"

    try:
        url = "https://dashscope.aliyuncs.com/api/v1/services/audio/asr/transcription"
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": content_type,
        }
        params = {
            "model": "paraformer-v2",
            "language_hints": [language] if language else [],
        }
        # Add parameters as query string
        url_with_params = f"{url}?{'&'.join([f'{k}={v}' for k, v in params.items()])}"

        async with httpx.AsyncClient(timeout=httpx.Timeout(60.0)) as client:
            response = await client.post(
                url_with_params,
                content=audio_bytes,
                headers=headers,
            )

        if response.status_code != 200:
            return f"[语音识别失败: HTTP {response.status_code} {response.text}]"

        result = response.json()
        if result.get("status_code") != 200:
            return f"[语音识别失败: {result.get('message', 'unknown error')}]"

        # Extract the transcription
        sentences = result.get("output", {}).get("results", {}).get("sentence", [])
        text = "".join(s.get("text", "") for s in sentences)
        return _correct_tech_terms(_restore_tech_terms(_to_simplified(text.strip())))

    except Exception as e:
        return f"[语音识别失败: {str(e)}]"


def _get_whisper_model(model_size: str = "tiny"):
    """Load Whisper model once (singleton), prefer tiny for speed. Thread-safe."""
    global _whisper_model
    if _whisper_model is None:
        with _whisper_lock:
            if _whisper_model is None:
                from faster_whisper import WhisperModel
                # cpu_threads/num_workers 固定,避免在某些机器上回退到极慢的
                # 单线程参考实现(曾出现 2.75s 音频解码 56s 的极端情况)。
                _whisper_model = WhisperModel(
                    model_size, device="cpu", compute_type="int8",
                    cpu_threads=4, num_workers=1,
                )
    return _whisper_model


async def transcribe_local(audio_bytes: bytes, model_size: str = "tiny",
                     language: str = "zh") -> str:
    """Transcribe audio bytes to text using local Whisper model."""
    try:
        model = _get_whisper_model(model_size)

        # Determine suffix from audio magic bytes
        suffix = ".webm"
        if audio_bytes[:4] == b"RIFF":
            suffix = ".wav"
        elif audio_bytes[:3] == b"ID3" or audio_bytes[:2] == b"\xff\xfb":
            suffix = ".mp3"
        elif audio_bytes[:4] == b"OggS":
            suffix = ".ogg"

        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as f:
            f.write(audio_bytes)
            temp_path = f.name

        try:
            # beam_size=1 + 关闭 VAD:本地 tiny 模型下解码最快(实测 2.75s 音频
            # 约 0.4s),且不会因为 VAD 把短片段/轻声句子整段过滤掉导致 interim
            # 出空。长静音由 whisper 自身处理,不影响最终文本。
            kwargs = dict(language=language, beam_size=1, vad_filter=False)
            segments, info = model.transcribe(temp_path, **kwargs)
            text = "".join(seg.text for seg in segments)
            return _correct_tech_terms(_restore_tech_terms(_to_simplified(text.strip())))
        finally:
            os.unlink(temp_path)

    except ImportError:
        return "[语音识别模块未安装: pip install faster-whisper]"
    except Exception as e:
        return f"[语音识别失败: {str(e)}]"


async def transcribe(audio_bytes: bytes, model: str = "dashscope",
                     language: str = "zh", llm_client=None, user_id=None) -> str:
    """
    Main transcribe entry point.
    model: "dashscope" (cloud) or "whisper" (local)

    llm_client: 可选的已计费 LLM 客户端。若传入，识别完成(字典兜底修正后)
        会再做一次 LLM 技术语境纠错(贴合技术、修正音近/形近误识)；
        配额不足或异常时自动退回字典修正结果，不破坏文本。
    """
    if model == "dashscope":
        api_key = _get_dashscope_api_key()
        if api_key:
            text = await transcribe_dashscope(audio_bytes, language)
        else:
            # Fallback to local if no API key
            text = await transcribe_local(audio_bytes, "tiny", language)
    else:
        text = await transcribe_local(audio_bytes, "tiny", language)

    # 错误标记(以 "[" 开头)不做二次纠错，原样返回让上层按异常处理
    if text.startswith("["):
        return text
    if llm_client is not None:
        text = await correct_text_with_llm(text, llm_client, user_id)
    return text


# ── LLM 技术语境二次纠错（自动纠错 + 贴合技术） ──
# 在字典兜底修正(_correct_tech_terms/_restore_tech_terms/_to_simplified)之后，
# 用 LLM 处理字典未覆盖的音近/形近/语义误识。仅做必要纠错，不改变原意。
_LLM_CORRECTION_SYSTEM = (
    "你是技术面试场景的语音识别纠错器。输入是一段语音识别的候选文本，"
    "可能因音近或形近被误识（例如 县城池→线程池、陶艺分歧→逃逸分析、密等→幂等、"
    "死琐→死锁、拉机回收→垃圾回收）。\n"
    "请在不改变原意的前提下修正技术专名与术语误识，并保留英文技术专名原文"
    "（Redis、JVM、GC、MySQL、Kafka、Docker、Kubernetes、gRPC、Spring、Nginx、"
    "volatile、synchronized、ThreadLocal 等），不要将它们音译或翻译成中文。\n"
    "只做必要纠错，不要润色、不要改写表达、不要补充内容；若文本没有明显错误，原样返回。"
    "只输出修正后的文本本身，不要任何解释，不要用引号包裹。"
)


async def correct_text_with_llm(text: str, llm_client, user_id=None) -> str:
    """在字典兜底修正之后，用 LLM 做技术语境二次纠错。

    仅当 llm_client 可用时调用；配额不足(返回 None)或异常时原样退回字典结果。
    带安全护栏：模型若返回空或严重丢失内容，保留原结果，绝不损坏文本。
    """
    if not text or not text.strip():
        return text
    if llm_client is None:
        return text
    try:
        if getattr(llm_client, "metered", False):
            resp = await llm_client.generate(
                text, system_prompt=_LLM_CORRECTION_SYSTEM, user_id=user_id
            )
        elif hasattr(llm_client, "generate"):
            resp = await llm_client.generate(text, system_prompt=_LLM_CORRECTION_SYSTEM)
        else:
            return text
        if not resp:
            return text
        corrected = resp.strip().strip('"').strip("'").strip()
        # 护栏：模型返回空或严重丢失内容(< 原文 50%)，保留字典修正结果
        if not corrected or len(corrected) < max(1, len(text.strip()) * 0.5):
            return text
        return corrected
    except Exception:
        return text
