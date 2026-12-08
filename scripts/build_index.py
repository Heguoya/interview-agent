#!/usr/bin/env python
"""
Build vector index for Interview Agent.
Usage: python build_index.py [--qa-only] [--domain XX]
"""

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from rag.index_builder import build_index

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Build Interview Agent vector index")
    parser.add_argument("--repo", default="D:/Evan/study-project/interview")
    parser.add_argument("--qa-only", action="store_true")
    parser.add_argument("--domain", default="")
    parser.add_argument("--backend", default="chromadb")
    parser.add_argument("--persist-dir", default="./chroma_db")
    parser.add_argument("--device", default="cpu")
    args = parser.parse_args()

    build_index(
        repo_root=args.repo,
        backend=args.backend,
        persist_dir=args.persist_dir,
        domain_filter=args.domain,
        qa_only=args.qa_only,
        device=args.device,
    )
