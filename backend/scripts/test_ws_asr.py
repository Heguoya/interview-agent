"""End-to-end test for the streaming ASR WebSocket endpoint."""
import asyncio
import io
import sys
import websockets
import edge_tts
import av

WS_URL = "ws://localhost:8000/ws/asr/test_e2e?token="  # DEV_MODE -> dev_user
PHRASE = "请解释逃逸分析的原理，以及县城池的工作机制，还有密等接口的设计。"


async def synth_wav(text):
    mp3 = io.BytesIO()
    comm = edge_tts.Communicate(text, "zh-CN-XiaoxiaoNeural")
    async for chunk in comm.stream():
        if chunk["type"] == "audio":
            mp3.write(chunk["data"])
    mp3.seek(0)
    # transcode mp3 -> 16k mono wav via PyAV
    out = io.BytesIO()
    inp = av.open(mp3)
    o = av.open(out, "w", format="wav")
    ostream = o.add_stream("pcm_s16le", rate=16000)
    ostream.layout = "mono"
    for frame in inp.decode(audio=0):
        frame.pts = None
        for p in ostream.encode(frame):
            o.mux(p)
    for p in ostream.encode(None):
        o.mux(p)
    o.close()
    return out.getvalue()


async def main():
    print("[1] synthesizing speech (needs internet for edge-tts)...")
    try:
        wav = await synth_wav(PHRASE)
        print(f"    wav bytes = {len(wav)}")
    except Exception as e:
        print(f"    edge-tts failed: {e}; using fallback sine tone")
        # fallback: 2s 16k mono sine -> whisper returns empty, still exercises WS
        import struct, math
        sr = 16000
        buf = bytearray()
        for i in range(sr * 2):
            v = int(32767 * 0.2 * math.sin(2 * math.pi * 440 * i / sr))
            buf += struct.pack("<h", v)
        wav = b"RIFF" + (len(buf) + 36).to_bytes(4, "little") + b"WAVEfmt " + \
              (16).to_bytes(4, "little") + (1).to_bytes(2, "little") + (1).to_bytes(2, "little") + \
              sr.to_bytes(4, "little") + (sr * 2).to_bytes(4, "little") + (2).to_bytes(2, "little") + \
              (16).to_bytes(2, "little") + b"data" + len(buf).to_bytes(4, "little") + bytes(buf)

    print("[2] connecting to", WS_URL)
    async with websockets.connect(WS_URL, ping_interval=None, ping_timeout=None) as ws:
        # send in ~4KB chunks as binary
        chunk = 4096
        n = 0
        for i in range(0, len(wav), chunk):
            await ws.send(wav[i:i + chunk])
            n += 1
            await asyncio.sleep(0.05)
        print(f"    sent {n} binary chunks")
        await ws.send('{"type":"end"}')
        print("[3] waiting for server messages...")
        while True:
            try:
                msg = await asyncio.wait_for(ws.recv(), timeout=60)
            except asyncio.TimeoutError:
                print("    TIMEOUT waiting for final")
                break
            if isinstance(msg, bytes):
                print("    (binary msg ignored)")
                continue
            data = __import__("json").loads(msg)
            t = data.get("type")
            print(f"    <- {t}: {data.get('text', data.get('message',''))!r}")
            if t in ("final", "error", "cancelled"):
                break


if __name__ == "__main__":
    asyncio.run(main())
