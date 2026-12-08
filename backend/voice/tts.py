"""
TTS Service: Edge-TTS (free) with Qianwen CosyVoice as premium alternative.
"""

import asyncio
import io
import tempfile


async def tts_edge(text: str, voice: str = "zh-CN-XiaoxiaoNeural",
                    rate: str = "+0%") -> bytes:
    """Generate speech using Microsoft Edge TTS (free)."""
    import edge_tts
    communicate = edge_tts.Communicate(text, voice, rate=rate)
    chunks = []
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            chunks.append(chunk["data"])
    return b"".join(chunks)


async def tts_qianwen(text: str, api_key: str = "",
                       voice: str = "longxiaochun",
                       model: str = "cosyvoice-v1") -> bytes:
    """Generate speech using Alibaba Qianwen CosyVoice."""
    import dashscope
    dashscope.api_key = api_key
    from dashscope.audio.tts import SpeechSynthesizer

    result = SpeechSynthesizer.call(
        model=model,
        voice=voice,
        text=text,
        format="wav",
    )
    if result.get_audio_data():
        return result.get_audio_data()
    raise RuntimeError(f"TTS failed: {result.get_message()}")


async def text_to_speech(text: str, provider: str = "edge-tts",
                         voice: str = "zh-CN-XiaoxiaoNeural",
                         api_key: str = "", **kwargs) -> bytes:
    """Unified TTS interface."""
    if provider == "qianwen":
        return await tts_qianwen(text, api_key=api_key, voice=voice, **kwargs)
    else:
        return await tts_edge(text, voice=voice, **kwargs)
