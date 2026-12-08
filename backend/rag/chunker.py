"""
Chunker: splits Markdown documents by ## headers for natural semantic chunks.
"""

import re
import logging
from typing import List
from llama_index.core import Document
from llama_index.core.node_parser import MarkdownNodeParser, SentenceSplitter
from llama_index.core.schema import BaseNode

logger = logging.getLogger(__name__)


def chunk_documents(
    documents: List[Document],
    chunk_size: int = 512,
    chunk_overlap: int = 128,
) -> List[BaseNode]:
    md_parser = MarkdownNodeParser()
    sentence_splitter = SentenceSplitter(chunk_size=chunk_size, chunk_overlap=chunk_overlap)
    all_nodes = []

    for doc in documents:
        nodes = md_parser.get_nodes_from_documents([doc])
        is_qa = doc.metadata.get("is_qa", False)
        for node in nodes:
            node_text = node.get_content()
            if isinstance(node_text, bytes):
                node_text = node_text.decode("utf-8")
            if _should_skip(str(node_text)):
                continue
            for key in ("domain_id", "domain_name", "subdomain", "topic",
                        "title", "level", "is_qa", "source", "filename"):
                if key in doc.metadata and key not in node.metadata:
                    node.metadata[key] = doc.metadata[key]
            node.metadata["chunk_type"] = "qa" if is_qa else "knowledge"
            if is_qa and len(str(node_text)) > chunk_size * 2:
                sub_nodes = sentence_splitter.get_nodes_from_documents(
                    [Document(text=str(node_text), metadata=node.metadata)]
                )
                for sn in sub_nodes:
                    sn.metadata.update(node.metadata)
                    sn.metadata["chunk_type"] = "qa_sub"
                all_nodes.extend(sub_nodes)
            else:
                all_nodes.append(node)
    logger.info("Chunked %d docs -> %d nodes", len(documents), len(all_nodes))
    return all_nodes


def _should_skip(text: str) -> bool:
    if not text or len(text.strip()) < 20:
        return True
    lines = text.strip().split("\n")
    nav_patterns = [
        r"^[⬅️➡️🏠←→↩].*$",
        r"^> \[上一篇\]",
        r"^> \[下一篇\]",
    ]
    content_lines = [l for l in lines if l.strip()
                     and not any(re.match(p, l.strip()) for p in nav_patterns)]
    if lines and len(content_lines) / len(lines) < 0.4:
        return True
    return False
