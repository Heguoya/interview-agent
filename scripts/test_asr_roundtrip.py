"""ASR 链路实测：TTS 生成语音 -> ASR 识别，验证整条语音通道（dev 模式免登录）。"""
import json
import urllib.request
import urllib.error

BASE = "http://localhost:8000"
TEXT = "你好，这是语音识别测试，今天天气真好。"


def post_json(path, payload):
    req = urllib.request.Request(
        f"{BASE}{path}", data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"}, method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read(), r.headers.get("Content-Type", "")


def main():
    # 1) TTS 生成语音
    try:
        body, ctype = post_json("/api/voice/tts", {"text": TEXT})
    except urllib.error.HTTPError as e:
        print(f"[TTS] HTTP 错误 {e.code}: {e.read().decode()[:200]}")
        return
    print(f"[TTS] 生成音频 {len(body)} bytes, type={ctype}")

    # 2) 把音频喂给 ASR（multipart/form-data, 字段名 file）
    import io
    boundary = "----testboundary"
    head = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="tts.mp3"\r\n'
        f"Content-Type: audio/mpeg\r\n\r\n"
    ).encode()
    tail = f"\r\n--{boundary}--\r\n".encode()
    data = head + body + tail
    req = urllib.request.Request(
        f"{BASE}/api/voice/asr", data=data,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}, method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            resp = json.loads(r.read())
    except urllib.error.HTTPError as e:
        print(f"[ASR] HTTP 错误 {e.code}: {e.read().decode()[:300]}")
        return
    print(f"[ASR] 识别结果: {resp.get('text')!r}")


if __name__ == "__main__":
    main()
