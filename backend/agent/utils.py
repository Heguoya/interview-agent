"""
Shared utilities for agent modules — grade mapping, path sanitization.
"""

from typing import List


def grade(score: float) -> str:
    """Map a numeric score (0-100) to a Chinese grade label."""
    if score >= 85:
        return "优秀"
    if score >= 70:
        return "良好"
    if score >= 60:
        return "基础"
    return "需加强"


def sanitize_path(base_dir: str, relative_path: str) -> str | None:
    """Resolve *relative_path* against *base_dir* and verify it stays inside.

    Returns the resolved absolute path, or **None** if the result escapes
    *base_dir* (path-traversal guard).
    """
    import os
    real_base = os.path.realpath(base_dir)
    real_target = os.path.realpath(os.path.join(base_dir, relative_path))
    if not real_target.startswith(real_base + os.sep) and real_target != real_base:
        return None
    return real_target
