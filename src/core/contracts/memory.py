"""
src/core/contracts/memory.py — Hợp đồng Hồ sơ Tư duy Cá nhân Đồng bộ Hai Chiều.
"""
from dataclasses import dataclass, field
from typing import List, Literal, Optional

TraitBlock = Literal[
    "thinking_style",
    "collaboration_attitude",
    "research_taste",
    "active_insight",
]
TraitSource = Literal["manual", "distilled"]
TraitStatus = Literal["active", "pending_review", "tombstone"]


@dataclass
class CognitiveTrait:
    """Một đặc điểm tư duy hoặc đúc kết nghiên cứu của riêng người dùng."""

    memory_id: str
    block: TraitBlock
    statement: str
    source: TraitSource
    version: int = 1
    distinct_session_ids: List[str] = field(default_factory=list)
    status: TraitStatus = "active"
    expires_at: Optional[str] = None
    updated_at: str = ""
    synced_to_md: bool = False
    topic_contexts: List[str] = field(default_factory=list)


@dataclass(frozen=True)
class MemorySyncResult:
    """Kết quả tổng hợp 1 lượt đồng bộ hai chiều User_Profile.md <-> SQLite."""

    added: int = 0
    updated: int = 0
    tombstoned: int = 0
    promoted: int = 0
    aborted_mtime_conflict: bool = False
    conflicts: int = 0
    conflict_file: Optional[str] = None
