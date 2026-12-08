"""
Document Loader — recursively scans the repo .md files and returns Document objects.
Improved: better metadata extraction, encoding handling, and progress reporting.
"""

import os
import re
import logging
from pathlib import Path
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

DOMAIN_MAP = {
    "01-language-runtime": {"name": "语言与运行时", "slug": "language-runtime"},
    "02-framework": {"name": "框架与工程", "slug": "framework"},
    "03-data-middleware": {"name": "数据与中间件", "slug": "data-middleware"},
    "04-infrastructure": {"name": "基础设施与云", "slug": "infrastructure"},
    "05-architecture": {"name": "架构与设计", "slug": "architecture"},
    "06-quality-security": {"name": "质量与安全", "slug": "quality-security"},
    "07-leadership": {"name": "技术领导力", "slug": "leadership"},
    "08-management": {"name": "技术管理", "slug": "management"},
    "09-frontend-client": {"name": "前端与客户端", "slug": "frontend-client"},
    "10-ai-ml": {"name": "AI与机器学习", "slug": "ai-ml"},
    "11-blockchain-web3": {"name": "区块链与Web3", "slug": "blockchain-web3"},
    "domain-interview": {"name": "业务领域面试", "slug": "domain-interview"},
}

EXCLUDE_PATTERNS = {
    ".git", ".venv", ".cursor", ".workbuddy", ".idea", ".scratch",
    "node_modules", "__pycache__", "archive",
    "interview-web", "skills", "scripts", "hooks",
    "plans", "docs", "LICENSE", ".github", ".mock-interview-coach",
    "resume", "english-interview",
}


def extract_domain_info(file_path: str, repo_root: str) -> Dict[str, str]:
    rel_path = os.path.relpath(file_path, repo_root)
    parts = Path(rel_path).parts
    info = {
        "domain_id": "", "domain_name": "", "subdomain": "",
        "topic": "", "file_path": rel_path,
    }
    if parts:
        domain_id = parts[0]
        if domain_id in DOMAIN_MAP:
            info["domain_id"] = domain_id
            info["domain_name"] = DOMAIN_MAP[domain_id]["name"]
    if len(parts) >= 2:
        info["subdomain"] = parts[1]
    if len(parts) >= 3:
        info["topic"] = parts[2]
    info["filename"] = Path(file_path).stem
    return info


def extract_title_and_level(text: str):
    title = ""
    h1_match = re.search(r"^#\s+(.+)$", text, re.MULTILINE)
    if h1_match:
        title = h1_match.group(1).strip()
    # Remove emoji and special chars from title
    title = re.sub(r'[\U00010000-\U0010ffff]', '', title).strip()

    level = "P1"
    if "Staff" in text or "架构师" in text or "⭐⭐⭐" in text:
        level = "P3"
    elif "Senior" in text or "高级" in text or "⭐⭐" in text:
        level = "P2"

    # Extract section headers for better context
    sections = re.findall(r"^##\s+(.+)$", text, re.MULTILINE)
    word_count = len(text)

    return title, level, sections[:10], word_count


def load_documents(repo_root: str, verbose: bool = True, exclude_sources: set = None) -> list:
    from llama_index.core import Document
    documents = []
    stats = {"total_found": 0, "loaded": 0, "qa_files": 0, "skipped": 0, "errors": 0}

    all_files = []
    for root, dirs, files in os.walk(repo_root):
        dirs[:] = [d for d in dirs if d not in EXCLUDE_PATTERNS and not d.startswith(".")]
        for file in files:
            if not file.endswith(".md"):
                continue
            stats["total_found"] += 1
            all_files.append(os.path.join(root, file))

    if verbose:
        logger.info("  Found %d .md files, scanning...", stats['total_found'])

    for i, file_path in enumerate(all_files):
        if verbose and (i + 1) % 200 == 0:
            logger.info("  Progress: %d/%d files...", i + 1, len(all_files))

        try:
            with open(file_path, "r", encoding="utf-8", errors="replace") as f:
                content = f.read()
        except Exception:
            stats["errors"] += 1
            continue

        if not content.strip() or len(content.strip()) < 50:
            stats["skipped"] += 1
            continue

        domain_info = extract_domain_info(file_path, repo_root)
        rel_path = domain_info.get("file_path", "")
        if exclude_sources and rel_path in exclude_sources:
            stats["skipped"] += 1
            continue

        title, level, sections, word_count = extract_title_and_level(content)
        is_staff = file.startswith("97-")
        is_readme = file.startswith("00-README")

        # F2 fix: detect QA content from both filename AND embedded patterns
        is_qa = _detect_qa(file, content, is_readme)

        # source_type: classify for retrieval filter priority
        source_type = _classify_source(domain_info["domain_id"])

        if is_qa:
            stats["qa_files"] += 1

        metadata = {
            "source": domain_info["file_path"],
            "filename": domain_info["filename"],
            "domain_id": domain_info["domain_id"],
            "domain_name": domain_info["domain_name"],
            "subdomain": domain_info["subdomain"],
            "topic": domain_info["topic"],
            "title": title or domain_info["filename"],
            "level": level,
            "is_qa": is_qa,
            "is_staff": is_staff,
            "is_readme": is_readme,
            "source_type": source_type,
            "sections": ", ".join(sections[:5]),
            "word_count": word_count,
        }
        doc = Document(text=content, metadata=metadata, doc_id=domain_info["file_path"])
        documents.append(doc)
        stats["loaded"] += 1

    if verbose:
        logger.info("  Document loading complete: %s", stats)
    return documents


def _detect_qa(file_or_path: str, content: str, is_readme: bool) -> bool:
    """F2: detect QA content from filename patterns AND embedded content markers."""
    # Filename-based: 98-* files are explicit QA question banks
    filename = Path(file_or_path).name if isinstance(file_or_path, str) else str(file_or_path)
    if filename.startswith("98-"):
        return True
    if is_readme:
        return False
    # Content-based markers: embedded interview Q&A sections inside kit/domain files
    content_head = content[:2000]
    qa_markers = [
        r"## 大厂题",
        r"### Q[：:]",
        r"### 面试题",
        r"^type:\s*qa\s*$",
        r"## 面试高频题",
    ]
    for marker in qa_markers:
        if re.search(marker, content_head, re.MULTILINE | re.IGNORECASE):
            return True
    return False


def _classify_source(domain_id: str) -> str:
    """Classify document source for retrieval priority and filter routing."""
    if not domain_id:
        return "other"
    if domain_id == "domain-interview":
        return "domain"
    if domain_id.split("-")[0].isdigit() and 1 <= int(domain_id.split("-")[0]) <= 11:
        return "kit"
    return "other"
