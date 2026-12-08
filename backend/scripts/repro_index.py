import urllib.request, json

BASE = "http://localhost:8000"

def post(path, body):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read().decode())

def get(path):
    with urllib.request.urlopen(BASE + path, timeout=60) as r:
        return json.loads(r.read().decode())

# Start
data = post("/api/interview/start", {
    "position": "Java Developer", "level": "P6",
    "tech_stack": ["Java"], "question_count": 3,
})
print("=== START ===")
print("total_questions:", data.get("total_questions"))
cq = data.get("current_question")
print("current_question.index:", cq.get("index"), "| text:", (cq.get("question") or "")[:40])

prev_index = 0
for step in range(3):
    print(f"\n=== SUBMIT step {step+1} (answering question reported index={prev_index}) ===")
    res = post(f"/api/interview/{data['interview_id']}/answer", {"answer": f"test answer {step}"})
    print("returned type:", res.get("type"))
    print("returned question_index:", res.get("question_index"))
    print("returned has_next:", res.get("has_next"))
    nq = res.get("next_question")
    if nq:
        print("returned next_question.index:", nq.get("index"), "| text:", (nq.get("question") or "")[:40])
    else:
        print("returned next_question: None")
    prev_index = nq.get("index") if nq else None
    if not res.get("has_next"):
        print("=== get_summary ===")
        summ = get(f"/api/interview/{data['interview_id']}/summary")
        s = summ.get("summary", summ)
        print("overall_grade:", s.get("overall_grade"), "total_score:", s.get("total_score"))
        for i, r in enumerate(s.get("detailed_results", [])):
            print(f"  detailed[{i}] question_index_field={r.get('question_index')} question={(r.get('question') or '')[:35]} grade={r.get('grade')}")
        break
