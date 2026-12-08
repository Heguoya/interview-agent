"""
Index Builder: one-click CLI to build the full vector index.
Supports incremental build and progress reporting.

Usage:
    python -m rag.index_builder --repo ./knowledge
    python -m rag.index_builder --repo ./knowledge --domain 05-architecture
    python -m rag.index_builder --repo ./knowledge --qa-only
"""

import sys
import time
import os
import logging
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

logger = logging.getLogger(__name__)

from rag.document_loader import load_documents
from rag.chunker import chunk_documents
from rag.embedder import get_embedder
from rag.vector_store import create_vector_store


def build_index(repo_root: str, backend: str = "chromadb", persist_dir: str = "./chroma_db",
                domain_filter: str = "", qa_only: bool = False,
                embedding_model: str = "BAAI/bge-small-zh-v1.5", device: str = "cpu",
                use_ollama: bool = False, chunk_size: int = 512,
                chunk_overlap: int = 128, incremental: bool = False,
                db_url: str = "", **kwargs) -> dict:
    logger.info("\n%s", "=" * 60)
    logger.info("  Interview Agent - Vector Index Builder")
    logger.info("%s\n", "=" * 60)
    logger.info("Repo: %s", repo_root)
    logger.info("Backend: %s | Embedding: %s | Device: %s", backend, embedding_model, device)
    logger.info("Domain: %s | QA only: %s | Incremental: %s\n", domain_filter or "all", qa_only, incremental)

    t_start = time.time()

    store = None  # will be created in step 0 for incremental or step 4 for full build

    # For incremental: connect to existing store first to get indexed sources
    exclude_sources = set()
    if incremental:
        logger.info("[0/4] Connecting to existing vector store for incremental check...")
        store = create_vector_store(backend=backend, persist_dir=persist_dir,
                                    embedding_dim=512, db_url=db_url or None, **kwargs)
        try:
            if hasattr(store, "get_indexed_sources"):
                exclude_sources = store.get_indexed_sources()
                logger.info("  -> %d already indexed sources, will skip them", len(exclude_sources))
            elif hasattr(store, "collection"):
                existing = store.collection.get(include=["metadatas"])
                if existing["metadatas"]:
                    for meta in existing["metadatas"]:
                        src = meta.get("source", "")
                        if src:
                            exclude_sources.add(src)
                    logger.info("  -> %d already indexed sources, will skip them", len(exclude_sources))
        except Exception as e:
            logger.warning("  -> Could not read existing sources: %s", e)

    # 1. Load
    t0 = time.time()
    logger.info("[1/4] Loading documents...")
    docs = load_documents(repo_root, verbose=True, exclude_sources=exclude_sources if incremental else None)
    if domain_filter:
        docs = [d for d in docs if d.metadata.get("domain_id", "").startswith(domain_filter)]
    if qa_only:
        docs = [d for d in docs if d.metadata.get("is_qa")]
    logger.info("  -> %d documents (%.1fs)", len(docs), time.time() - t0)

    if not docs:
        return {"error": "no_documents"}

    # 2. Chunk
    t0 = time.time()
    logger.info("[2/4] Chunking (Markdown-aware)...")
    nodes = chunk_documents(docs, chunk_size=chunk_size, chunk_overlap=chunk_overlap)
    logger.info("  -> %d chunks (%.1fs)", len(nodes), time.time() - t0)

    # 3. Embed
    t0 = time.time()
    logger.info("[3/4] Embedding (this may take a while for large repos)...")
    embedder = get_embedder(model_name=embedding_model, device=device, use_ollama=use_ollama)
    texts = [str(n.get_content() if hasattr(n, "get_content") else n) for n in nodes]

    # Batch embedding with progress
    batch_size = 100
    all_embeddings = []
    for i in range(0, len(texts), batch_size):
        batch = texts[i:i+batch_size]
        batch_embs = embedder.embed(batch)
        all_embeddings.extend(batch_embs)
        done = min(i + batch_size, len(texts))
        if (i // batch_size + 1) % 5 == 0 or done == len(texts):
            logger.info("  Embedded %d/%d chunks...", done, len(texts))
    embeddings = all_embeddings
    logger.info("  -> %d vectors, dim=%d (%.1fs)", len(embeddings), embedder.dimension, time.time() - t0)

    # 4. Store
    t0 = time.time()
    logger.info("[4/4] Storing...")
    if store is None:
        # Full build: wipe and re-create collection
        store = create_vector_store(backend=backend, persist_dir=persist_dir,
                                    embedding_dim=embedder.dimension, reset=True,
                                    db_url=db_url or None, **kwargs)
    store.add(nodes, embeddings)
    elapsed = time.time() - t0
    logger.info("  -> %d vectors stored (%.1fs)\n", store.count, elapsed)

    stats = {"documents": len(docs), "chunks": len(nodes), "vectors": store.count,
             "dimension": embedder.dimension, "backend": backend,
             "elapsed_total": round(time.time() - t_start, 1)}
    logger.info("\n%s", "=" * 60)
    logger.info("  Index build complete!")
    logger.info("  %d docs -> %d chunks -> %d vectors", stats['documents'], stats['chunks'], stats['vectors'])
    logger.info("  Total time: %ds", stats['elapsed_total'])
    logger.info("%s\n", "=" * 60)
    return stats


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Build vector index for Interview Agent")
    parser.add_argument("--repo", default=os.getenv("REPO_ROOT", "./knowledge"))
    parser.add_argument("--backend", default="chromadb", choices=["chromadb", "redis", "pgvector"])
    parser.add_argument("--persist-dir", default="./chroma_db")
    parser.add_argument("--domain", default="")
    parser.add_argument("--qa-only", action="store_true")
    parser.add_argument("--embedding-model", default="BAAI/bge-small-zh-v1.5")
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--use-ollama", action="store_true")
    parser.add_argument("--chunk-size", type=int, default=512)
    parser.add_argument("--incremental", action="store_true", help="Skip already-indexed docs")
    parser.add_argument("--db-url", default=os.getenv("DB_PATH", ""),
                        help="PG connection URL (pgvector backend)")
    args = parser.parse_args()
    build_index(repo_root=args.repo, backend=args.backend, persist_dir=args.persist_dir,
                domain_filter=args.domain, qa_only=args.qa_only,
                embedding_model=args.embedding_model, device=args.device,
                use_ollama=args.use_ollama, chunk_size=args.chunk_size,
                incremental=args.incremental, db_url=args.db_url)
