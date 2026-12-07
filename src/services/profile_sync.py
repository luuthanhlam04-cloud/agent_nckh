"""
src/services/profile_sync.py — Đồng bộ Hai Chiều An Toàn: Obsidian User_Profile.md <-> SQLite CRUD.
Hỗ trợ sửa/xóa tay trên Markdown, thăng cấp `- [x]`, transaction nguyên tử, `synced_to_md` chống
tombstone nhầm sau crash, và xuất file `.conflict.md` khi 2 phía cùng sửa (không ghi đè âm thầm).
"""
import hashlib
import logging
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from src.core.contracts.memory import CognitiveTrait, MemorySyncResult, TraitBlock
from src.core.interfaces import IMemoryStore

logger = logging.getLogger("ProfileSync")

_SECTION_HEADERS: Tuple[Tuple[TraitBlock | str, str], ...] = (
    ("thinking_style", "## 1. Thinking Style"),
    ("collaboration_attitude", "## 2. Collaboration Attitude"),
    ("research_taste", "## 3. Research Taste"),
    ("active_insight", "## 4. Active Insights"),
    ("pending_review", "## 5. Pending Review"),
)

_ACTIVE_LINE_RE = re.compile(
    r"^\s*-\s*\[(mem_[A-Za-z0-9_]+)\s*\|\s*(manual|distilled)\s*\|\s*v(\d+)\]\s*(.+?)\s*$"
)
_PENDING_LINE_RE = re.compile(
    r"^\s*-\s*\[([ xX])\]\s*\[(mem_[A-Za-z0-9_]+)\s*\|\s*([a-z_]+)\]\s*(.+?)\s*$"
)
_PLAIN_BULLET_RE = re.compile(r"^\s*-\s+(?!\[[ xX]\])(.+?)\s*$")


class _MtimeConflictRollback(Exception):
    """Nội bộ dùng để rollback SQLite transaction nếu file thay đổi lúc đang sync."""


def _new_mem_id(block: str, statement: str) -> str:
    digest = hashlib.sha1(f"{block}:{statement}".encode("utf-8")).hexdigest()[:8]
    return f"mem_{digest}"


def _detect_block(line: str) -> Optional[str]:
    low = line.strip().lower()
    if not low.startswith("##"):
        return None
    for block_key, header in _SECTION_HEADERS:
        if header.lower() in low or block_key in low:
            return block_key
    return None


class ProfileSyncService:
    """Điều phối đồng bộ hai chiều giữa Markdown User_Profile.md và SQLiteMemoryStore."""

    def __init__(self, store: IMemoryStore, profile_path: str) -> None:
        self._store = store
        self._path = Path(profile_path)

    def _parse_markdown(self, raw: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        active_items: List[Dict[str, Any]] = []
        pending_items: List[Dict[str, Any]] = []
        current_section: Optional[str] = None

        for line in raw.splitlines():
            sec = _detect_block(line)
            if sec:
                current_section = sec
                continue
            if not current_section:
                continue

            if current_section == "pending_review":
                mp = _PENDING_LINE_RE.match(line)
                if mp:
                    pending_items.append(
                        {
                            "checked": mp.group(1).lower() == "x",
                            "memory_id": mp.group(2),
                            "block": mp.group(3),
                            "statement": mp.group(4),
                        }
                    )
                continue

            ma = _ACTIVE_LINE_RE.match(line)
            if ma:
                active_items.append(
                    {
                        "memory_id": ma.group(1),
                        "source": ma.group(2),
                        "version": ma.group(3),
                        "block": current_section,
                        "statement": ma.group(4),
                    }
                )
                continue

            mb = _PLAIN_BULLET_RE.match(line)
            if mb:
                stmt = mb.group(1).strip()
                if stmt and not stmt.startswith("["):
                    active_items.append(
                        {
                            "memory_id": "",
                            "source": "manual",
                            "version": "1",
                            "block": current_section,
                            "statement": stmt,
                        }
                    )
        return active_items, pending_items

    def _render_markdown(self) -> Tuple[str, List[str]]:
        active = self._store.get_traits(status="active")
        pending = self._store.get_traits(status="pending_review")
        by_block: Dict[str, List[CognitiveTrait]] = {
            "thinking_style": [],
            "collaboration_attitude": [],
            "research_taste": [],
            "active_insight": [],
        }
        rendered_ids: List[str] = []
        for t in active:
            by_block.setdefault(t.block, []).append(t)
            rendered_ids.append(t.memory_id)
        for p in pending:
            rendered_ids.append(p.memory_id)

        lines = [
            "# Personal Cognitive Profile (`User_Profile.md`)",
            "",
            "> Đồng bộ hai chiều với SQLite (`cognitive_traits`). "
            "Sửa câu giữ ID = cập nhật; xóa dòng = xóa mềm (tombstone); tick `[x]` ở mục 5 = duyệt thủ công.",
            "",
        ]
        for key, header in _SECTION_HEADERS:
            lines.append(header)
            if key == "pending_review":
                for p in pending:
                    lines.append(f"- [ ] [{p.memory_id} | {p.block}] {p.statement}")
            else:
                for t in by_block.get(key, []):
                    lines.append(f"- [{t.memory_id} | {t.source} | v{t.version}] {t.statement}")
            lines.append("")
        return "\n".join(lines).rstrip() + "\n", rendered_ids

    def _atomic_write_if_unchanged(self, content: str, expected_mtime_ns: Optional[int]) -> bool:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        if expected_mtime_ns is not None and self._path.exists():
            current_mtime = self._path.stat().st_mtime_ns
            if current_mtime != expected_mtime_ns:
                logger.warning("[ProfileSync] File đã thay đổi ngoài luồng — hủy lượt ghi để tránh mất dữ liệu.")
                return False
        tmp_path = self._path.with_name(f".{self._path.name}.tmp")
        tmp_path.write_text(content, encoding="utf-8")
        os.replace(str(tmp_path), str(self._path))
        return True

    def _write_conflict_file(self, conflict_rows: List[Dict[str, str]]) -> Optional[str]:
        if not conflict_rows:
            return None
        cpath = self._path.with_name(f"{self._path.stem}.conflict.md")
        lines = [
            "# Cognitive Profile Sync Conflicts",
            "",
            "> Hai phía SQLite và Markdown cùng chỉnh sửa trước khi đồng bộ. "
            "Hãy giữ phiên bản bạn muốn trong `User_Profile.md` và xóa file này sau khi xử lý.",
            "",
        ]
        for c in conflict_rows:
            lines.extend(
                [
                    f"## [{c['memory_id']}] ({c['block']})",
                    f"- **SQLite version:** {c['sqlite_statement']}",
                    f"- **Markdown version:** {c['markdown_statement']}",
                    "",
                ]
            )
        tmp = cpath.with_name(f".{cpath.name}.tmp")
        tmp.write_text("\n".join(lines), encoding="utf-8")
        os.replace(str(tmp), str(cpath))
        return str(cpath)

    def _apply_active_item(
        self,
        item: Dict[str, Any],
        db_by_id: Dict[str, CognitiveTrait],
        seen_ids: set[str],
        conflict_rows: List[Dict[str, str]],
    ) -> Tuple[int, int]:
        mid = item["memory_id"] or _new_mem_id(item["block"], item["statement"])
        while not item["memory_id"] and mid in db_by_id:
            mid = _new_mem_id(item["block"], item["statement"] + mid)
        seen_ids.add(mid)
        existing = db_by_id.get(mid)
        if existing is None:
            self._store.upsert_trait(
                CognitiveTrait(
                    mid, item["block"], item["statement"], "manual", 1, status="active", synced_to_md=True
                )
            )
            return 1, 0

        if existing.statement != item["statement"] and not existing.synced_to_md:
            conflict_rows.append(
                {
                    "memory_id": mid,
                    "block": item["block"],
                    "sqlite_statement": existing.statement,
                    "markdown_statement": item["statement"],
                }
            )
            return 0, 0

        if existing.statement != item["statement"] or existing.status != "active" or existing.block != item["block"]:
            self._store.upsert_trait(
                CognitiveTrait(
                    mid,
                    item["block"],
                    item["statement"],
                    "manual",
                    existing.version,
                    existing.distinct_session_ids,
                    "active",
                    existing.expires_at,
                    synced_to_md=True,
                    topic_contexts=existing.topic_contexts,
                )
            )
            return 0, 1
        return 0, 0

    def _apply_parsed_changes(
        self,
        active_items: List[Dict[str, Any]],
        pending_items: List[Dict[str, Any]],
        db_by_id: Dict[str, CognitiveTrait],
        expected_mtime_ns: Optional[int] = None,
    ) -> Tuple[int, int, int, int, List[Dict[str, str]]]:
        added = updated = tombstoned = promoted = 0
        seen_ids: set[str] = set()
        conflict_rows: List[Dict[str, str]] = []

        for item in active_items:
            a, u = self._apply_active_item(item, db_by_id, seen_ids, conflict_rows)
            added += a
            updated += u

        for pitem in pending_items:
            mid = pitem["memory_id"]
            seen_ids.add(mid)
            if pitem["checked"] and self._store.promote_pending_trait(mid, statement=pitem["statement"]):
                promoted += 1

        for existing in db_by_id.values():
            if existing.status in ("active", "pending_review") and existing.memory_id not in seen_ids:
                if existing.synced_to_md:
                    if self._store.mark_tombstone(existing.memory_id):
                        tombstoned += 1

        if expected_mtime_ns is not None and self._path.exists():
            if self._path.stat().st_mtime_ns != expected_mtime_ns:
                raise _MtimeConflictRollback("File modified concurrently before commit")

        return added, updated, tombstoned, promoted, conflict_rows

    def _mark_rendered_synced(self, rendered_ids: List[str]) -> None:
        if rendered_ids and hasattr(self._store, "mark_traits_synced_to_md"):
            self._store.mark_traits_synced_to_md(rendered_ids)

    def sync(self) -> MemorySyncResult:
        """Đồng bộ hai chiều Markdown <-> SQLite một lượt nguyên tử an toàn."""
        if not self._path.exists():
            rendered, rendered_ids = self._render_markdown()
            if self._atomic_write_if_unchanged(rendered, expected_mtime_ns=None):
                self._mark_rendered_synced(rendered_ids)
            return MemorySyncResult()

        mtime_ns = self._path.stat().st_mtime_ns
        raw = self._path.read_text(encoding="utf-8")
        active_items, pending_items = self._parse_markdown(raw)
        db_by_id = {t.memory_id: t for t in self._store.get_traits()}

        def _run_tx(_store: Any) -> Tuple[int, int, int, int, List[Dict[str, str]]]:
            return self._apply_parsed_changes(
                active_items, pending_items, db_by_id, expected_mtime_ns=mtime_ns
            )

        try:
            if hasattr(self._store, "apply_trait_batch"):
                added, updated, tombstoned, promoted, conflicts = self._store.apply_trait_batch(_run_tx)
            else:
                added, updated, tombstoned, promoted, conflicts = _run_tx(self._store)
        except _MtimeConflictRollback:
            return MemorySyncResult(aborted_mtime_conflict=True)

        conflict_file = self._write_conflict_file(conflicts)
        rendered, rendered_ids = self._render_markdown()
        if rendered != raw:
            ok = self._atomic_write_if_unchanged(rendered, expected_mtime_ns=mtime_ns)
            if not ok:
                return MemorySyncResult(
                    added, updated, tombstoned, promoted, True, len(conflicts), conflict_file
                )
        self._mark_rendered_synced(rendered_ids)
        return MemorySyncResult(
            added=added,
            updated=updated,
            tombstoned=tombstoned,
            promoted=promoted,
            conflicts=len(conflicts),
            conflict_file=conflict_file,
        )
