"""实测一次真实面试评估，确认 LLM 反馈/参考答案的语言（繁体还是简体）。"""
import json
import urllib.request
import urllib.error

BASE = "http://localhost:8000"


def post(path, payload):
    req = urllib.request.Request(
        f"{BASE}{path}", data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"}, method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read())


def count_trad(s):
    # 常见繁体字，用于粗略判断
    trad = "們這個時來說話題圖書網際資訊開發給對應該當為從與體驗實際點擊選擇輸入請問語言程式設計會議覺得覺得較為優點缺點系統資料庫服務器進入網頁應用程式專案簡單複雜問題需要可以如果因為所以但是例如透過進行使用提供支援功能使用者介面"
    return sum(1 for ch in s if ch in trad)


def main():
    start = post("/api/interview/start", {
        "position": "Java Developer", "level": "P6",
        "tech_stack": ["Java"], "question_count": 3,
    })
    iid = start["interview_id"]
    print(f"[start] iid={iid}")

    ans = post(f"/api/interview/{iid}/answer", {
        "answer": "HashMap 底层是数组加链表，JDK8 之后链表长度超过8会转成红黑树，用来保证查询效率。",
    })
    feedback = ans.get("feedback", "")
    ref = ans.get("reference_answer", "")
    print("=== feedback ===")
    print(feedback)
    print("=== reference_answer ===")
    print(ref)
    print(f"\n[检测] feedback 繁体字数={count_trad(feedback)} / 总长={len(feedback)}")
    print(f"[检测] reference_answer 繁体字数={count_trad(ref)} / 总长={len(ref)}")


if __name__ == "__main__":
    main()
