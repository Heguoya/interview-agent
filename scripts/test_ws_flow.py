"""端到端验证 Web 真实 WebSocket 面试流程（模拟前端行为）。

流程：
  1. HTTP POST /api/interview/start -> 拿到 interview_id（会话在后端创建）
  2. WS 连接 ws://localhost:8000/ws/interview/{iid}（dev 模式无 token）
  3. WS 发送 submit_answer -> 收到 evaluation（含 has_next / next_question）
  4. WS 发送 get_summary -> 收到 summary

仅用于本地联调验证，不进版本库。
"""
import asyncio
import json
import urllib.request

BASE = "http://localhost:8000"
WS_BASE = "ws://localhost:8000"


async def main():
    # 1) HTTP start
    req = urllib.request.Request(
        f"{BASE}/api/interview/start",
        data=json.dumps({
            "position": "Java Developer", "level": "P6",
            "tech_stack": ["Java", "JVM"], "question_count": 3,
        }).encode(),
        headers={"Content-Type": "application/json"}, method="POST",
    )
    with urllib.request.urlopen(req) as resp:
        start = json.loads(resp.read())
    iid = start["interview_id"]
    print(f"[HTTP] start ok, interview_id={iid}, total={start['total_questions']}")

    import websockets
    uri = f"{WS_BASE}/ws/interview/{iid}"
    async with websockets.connect(uri) as ws:
        # 等待 connected
        msg = json.loads(await ws.recv())
        assert msg["type"] == "connected", msg
        print(f"[WS] connected: {msg.get('message')}")

        # 3) submit_answer
        await ws.send(json.dumps({"type": "submit_answer", "answer": "这是我的回答，关于 JVM 内存模型和 GC 算法。"}))
        resp = json.loads(await ws.recv())
        print(f"[WS] submit -> type={resp['type']} score={resp.get('score')} "
              f"has_next={resp.get('has_next')} has_summary={'summary' in resp}")

        # 4) get_summary
        await ws.send(json.dumps({"type": "get_summary"}))
        summ = json.loads(await ws.recv())
        print(f"[WS] summary -> type={summ.get('type')} "
              f"total_score={summ.get('summary', {}).get('total_score')}")

    print("\n✅ Web WebSocket 面试流程端到端验证通过")


if __name__ == "__main__":
    asyncio.run(main())
