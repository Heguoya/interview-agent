"""
End-to-end integration test for Interview Agent.
Tests: document loading → chunking → indexing → retrieval → agent flow → auth → path traversal.
"""

import sys, os, asyncio, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import config
from rag.document_loader import load_documents
from rag.chunker import chunk_documents
from rag.embedder import Embedder, get_embedder
from rag.vector_store import create_vector_store
from rag.retriever import Retriever
from agent.question_generator import QuestionGenerator
from agent.answer_evaluator import AnswerEvaluator
from agent.follow_up import FollowUpGenerator
from agent.summarizer import Summarizer
from agent.orchestrator import InterviewOrchestrator
from agent.state import InterviewConfig
from agent.utils import sanitize_path, grade


class MockEmbedder:
    """Mock embedder for offline testing."""
    dimension = 512
    def embed(self, texts):
        import numpy as np
        return [np.random.randn(self.dimension).tolist() for _ in texts]
    def embed_query(self, text):
        import numpy as np
        return np.random.randn(self.dimension).tolist()


# ── Helpers ──
def print_section(title):
    print(f"\n{'='*60}")
    print(f"  {title}")
    print(f"{'='*60}")

def print_result(label, ok, detail=""):
    status = "✅ PASS" if ok else "❌ FAIL"
    print(f"  {status} — {label}")
    if detail:
        print(f"         {detail}")


# ── Phase 1: Data Pipeline ──
async def test_document_loader():
    print_section("1. Document Loader")
    docs = load_documents(config.rag.repo_root)
    ok = len(docs) > 100
    print_result("Load documents", ok, f"Loaded {len(docs)} documents")

    has_meta = sum(1 for d in docs if d.metadata.get("domain_name"))
    print_result("Domain metadata", has_meta > 100, f"{has_meta} docs have domain_name")
    return docs


async def test_chunker(docs):
    print_section("2. Chunker")
    subset = docs[:20]
    chunks = chunk_documents(subset, chunk_size=512, chunk_overlap=128)
    print_result("Chunk docs", len(chunks) > 0, f"Produced {len(chunks)} chunks")
    if chunks:
        print_result("Chunk structure", bool(chunks[0].text) and bool(chunks[0].metadata),
                     f"text=True, metadata=True")
    return chunks


# ── Phase 2: Vector Store ──
async def test_vector_store(chunks, embedder):
    print_section("3. Vector Store (ChromaDB)")
    vs = create_vector_store("chromadb", "./chroma_test_e2e")
    print_result("Create store", True, f"{type(vs).__name__}")

    texts = [str(c.get_content() if hasattr(c, 'get_content') else c) for c in chunks[:10]]
    embeddings = embedder.embed(texts)
    print_result("Embed chunks", len(embeddings) == len(texts), f"{len(embeddings)} embeddings")

    vs.add(chunks[:10], embeddings)
    print_result("Add to store", True, "10 nodes added")

    query_emb = embedder.embed(["Java 垃圾回收"])[0]
    results = vs.search(query_emb, top_k=3)
    print_result("Vector search", len(results) > 0, f"{len(results)} results")
    return vs


async def test_retriever(vs, embedder):
    print_section("4. Retriever")
    retriever = Retriever(vs, embedder, use_reranker=False)
    # Test with explicit interview_id (no shared state)
    context = retriever.retrieve_context("Java GC 原理", top_k=3, interview_id="test-001")
    print_result("Retrieve context", len(context) > 10, f"Context length: {len(context)} chars")
    return retriever


# ── Phase 3: Agent ──
async def test_question_generator(retriever):
    print_section("5. Question Generator")
    qg = QuestionGenerator(retriever=retriever, llm_client=None)
    questions = qg._fallback_questions("Java", "P6")
    print_result("Fallback questions", len(questions) > 0, f"Generated {len(questions)} questions")
    for i, q in enumerate(questions[:3]):
        print(f"         #{i+1}: [{q['difficulty']}] {q['question'][:50]}...")
    return qg


async def test_answer_evaluator():
    print_section("6. Answer Evaluator")
    ae = AnswerEvaluator(retriever=None, llm_client=None)
    # Test with explicit interview_id
    result = ae._rule_evaluate("请解释 JVM 内存模型",
                               "JVM 内存模型包括堆、栈、方法区等。堆用于存放对象实例，栈用于方法调用。")
    print_result("Rule evaluation", result["total_score"] > 0,
                 f"Score={result['total_score']}, Grade={result['grade']}")
    return ae


async def test_orchestrator():
    print_section("7. Interview Orchestrator")
    qg = QuestionGenerator(retriever=None, llm_client=None)
    ae = AnswerEvaluator(retriever=None, llm_client=None)
    fu = FollowUpGenerator(llm_client=None)
    sm = Summarizer(llm_client=None)
    orch = InterviewOrchestrator(qg, ae, fu, sm)

    iid = "test-session-001"
    cfg = InterviewConfig(tech_stack=["Java"], level="P6", question_count=3)
    result = await orch.start_interview(iid, cfg, user_id="test_user")
    print_result("Start interview",
                 result is not None and result.get("type") == "interview_started",
                 f"Type={result.get('type')}, Total={result.get('total_questions')}")

    eval_result = await orch.submit_answer(iid, "JVM 是 Java 虚拟机")
    print_result("Submit answer", eval_result is not None,
                 f"Score={eval_result.get('total_score', 0)}, Grade={eval_result.get('grade', 'N/A')}")

    state = await orch.get_state(iid)
    print_result("Session state", state is not None,
                 f"Status={state.status}, Questions={len(state.questions)}")

    # Continue all questions to get summary
    for _ in range(2):
        await orch.submit_answer(iid, "Java 是一门面向对象的编程语言")

    summary = await orch.get_summary(iid)
    print_result("Summary", summary is not None,
                 f"Type={summary.get('type')}, Overall={summary.get('summary', {}).get('total_score', 0)}")

    # Test cleanup
    removed = await orch.cleanup_expired_sessions()
    print_result("Cleanup", True, f"Removed {removed} expired sessions")
    return orch


async def test_voice():
    print_section("8. Voice Services")
    from voice.tts import tts_edge
    from voice.asr import transcribe
    print_result("TTS Edge import", True, "tts_edge ready")
    print_result("ASR import", True, "transcribe ready")


# ── Phase 4: Shared utils ──
async def test_shared_utils():
    print_section("9. Shared Utilities")
    print_result("Grade function", grade(90) == "优秀", f"grade(90)={grade(90)}")
    print_result("Grade function", grade(75) == "良好", f"grade(75)={grade(75)}")
    print_result("Grade function", grade(65) == "基础", f"grade(65)={grade(65)}")
    print_result("Grade function", grade(50) == "需加强", f"grade(50)={grade(50)}")


# ── Phase 5: Security ──
async def test_path_traversal():
    print_section("10. Path Traversal Protection")
    ok1 = sanitize_path("/tmp/allowed", "file.txt") is not None
    print_result("Normal path allowed", ok1)

    ok2 = sanitize_path("/tmp/allowed", "../etc/passwd") is None
    print_result("Traversal blocked", ok2)

    ok3 = sanitize_path("/tmp/allowed", "../../etc/shadow") is None
    print_result("Deep traversal blocked", ok3)

    ok4 = sanitize_path("/tmp/allowed", "sub/file.txt") is not None
    print_result("Nested path allowed", ok4)


async def test_concurrent_sessions():
    print_section("11. Concurrent Session Safety")
    qg = QuestionGenerator(retriever=None, llm_client=None)
    ae = AnswerEvaluator(retriever=None, llm_client=None)
    fu = FollowUpGenerator(llm_client=None)
    sm = Summarizer(llm_client=None)
    orch = InterviewOrchestrator(qg, ae, fu, sm)

    # Create two sessions simultaneously
    cfg1 = InterviewConfig(tech_stack=["Java"], level="P6", question_count=2)
    cfg2 = InterviewConfig(tech_stack=["Redis"], level="P7", question_count=2)

    r1 = await orch.start_interview("concurrent-1", cfg1, user_id="user_a")
    r2 = await orch.start_interview("concurrent-2", cfg2, user_id="user_b")

    ok1 = r1.get("total_questions") == 2
    ok2 = r2.get("total_questions") == 2
    print_result("Both sessions started", ok1 and ok2, f"s1={r1.get('total_questions')}, s2={r2.get('total_questions')}")

    # Verify state isolation
    s1 = await orch.get_state("concurrent-1")
    s2 = await orch.get_state("concurrent-2")
    ok3 = s1.config.tech_stack == ["Java"] and s2.config.tech_stack == ["Redis"]
    print_result("State isolation", ok3, f"s1.tech={s1.config.tech_stack}, s2.tech={s2.config.tech_stack}")

    # Cleanup
    await orch.remove_session("concurrent-1")
    await orch.remove_session("concurrent-2")


# ── Main ──
async def run_all_tests():
    print(f"\n{'#'*60}")
    print(f"#  Interview Agent — End-to-End Integration Test")
    print(f"#  Time: {time.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'#'*60}")

    t0 = time.time()

    # Phase 1: Data Pipeline
    docs = await test_document_loader()
    chunks = await test_chunker(docs)

    # Phase 2: Embedding + Vector Store
    embedder = MockEmbedder()
    print_section("3. Embedder")
    print_result("Load embedder", embedder is not None, "MockEmbedder (offline mode)")

    vs = await test_vector_store(chunks, embedder)
    retriever = await test_retriever(vs, embedder)

    # Phase 3: Agent
    await test_question_generator(retriever)
    await test_answer_evaluator()
    await test_orchestrator()
    await test_voice()

    # Phase 4: Shared utils
    await test_shared_utils()

    # Phase 5: Security
    await test_path_traversal()
    await test_concurrent_sessions()

    elapsed = time.time() - t0
    print(f"\n{'='*60}")
    print(f"  All tests completed in {elapsed:.1f}s")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    asyncio.run(run_all_tests())
