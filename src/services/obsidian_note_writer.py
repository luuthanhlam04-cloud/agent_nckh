"""
src/services/obsidian_note_writer.py — Tạo và cập nhật Literature Note tinh gọn cho Obsidian.
Bảo vệ toàn bộ ghi chú viết tay ngoài managed region (`<!-- ds:auto:start/end -->`) và user YAML keys.
"""
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import yaml

from src.core.contracts.evidence import EvidenceSpan, ParseQualityReport
from src.core.contracts.scientific import CanonicalConcept, ScientificClaim

MANAGED_START = "<!-- ds:auto:start -->"
MANAGED_END = "<!-- ds:auto:end -->"


def _slugify(name: str) -> str:
    clean = re.sub(r"[^A-Za-z0-9._-]+", "_", (name or "paper").strip()).strip("_")
    return clean[:80] or "paper"


def _split_frontmatter(raw: str) -> Tuple[Dict[str, Any], str]:
    if not raw.startswith("---"):
        return {}, raw
    parts = raw.split("---", 2)
    if len(parts) < 3:
        return {}, raw
    try:
        meta = yaml.safe_load(parts[1]) or {}
        if not isinstance(meta, dict):
            meta = {}
    except Exception:
        meta = {}
    return meta, parts[2].lstrip("\r\n")


def _pdf_deep_link(doc_path: str, page: int) -> str:
    fname = Path(doc_path).name if doc_path else "document.pdf"
    rel = f"02_Knowledge/{fname}"
    if int(page) > 0:
        return f"[[{rel}#page={int(page)}|tr. {int(page)}]]"
    return f"[[{rel}|{fname}]]"


class ObsidianNoteWriter:
    """Xuất Literature Note chuẩn Obsidian (YAML Bases + [[Wikilinks]] + PDF #page links)."""

    def __init__(self, vault_path: str) -> None:
        self.vault_path = Path(vault_path)
        self.notes_dir = self.vault_path / "02_Knowledge" / "Notes"
        self.notes_dir.mkdir(parents=True, exist_ok=True)

    def _build_managed_body(
        self,
        title: str,
        doc_path: str,
        quality_report: Optional[ParseQualityReport],
        claims: List[ScientificClaim],
        spans_by_id: Dict[str, EvidenceSpan],
        concepts: List[CanonicalConcept],
        gems: Optional[List[str]] = None,
        caveats: Optional[List[str]] = None,
    ) -> str:
        lines: List[str] = [MANAGED_START, f"# {title}", ""]
        if quality_report and not quality_report.passed_gate:
            warn_str = "; ".join(quality_report.warnings) or "ParseQualityReport failed"
            lines.extend([f"> [!caution] Cảnh báo Chất lượng Parse", f"> {warn_str}", ""])

        concept_links = ", ".join(f"[[{c.preferred_en}]]" for c in concepts) if concepts else "_(Chưa có)_"
        lines.extend([f"**Khái niệm liên kết:** {concept_links}", f"**Tệp gốc:** {_pdf_deep_link(doc_path, 1)}", ""])

        if gems:
            lines.append("> [!tip] Methodological Gems")
            lines.extend(f"> - {g}" for g in gems)
            lines.append("")
        if caveats:
            lines.append("> [!warning] Hidden Caveats")
            lines.extend(f"> - {c}" for c in caveats)
            lines.append("")

        lines.append("## Scientific Claims (Đã kiểm định nguyên văn)")
        if not claims:
            lines.append("- _(Chưa trích xuất hoặc tài liệu không qua Parse Gate)_")
        for clm in claims:
            sp = spans_by_id.get(clm.evidence_id)
            cite = _pdf_deep_link(sp.doc_path if sp else doc_path, sp.page if sp else 0)
            lines.append(f"- **[{clm.claim_type}]** {clm.claim_text} ({cite})")
        lines.append(MANAGED_END)
        return "\n".join(lines)

    def _merge_managed_region(self, existing_body: str, managed_block: str) -> str:
        if MANAGED_START in existing_body and MANAGED_END in existing_body:
            before, rest = existing_body.split(MANAGED_START, 1)
            _, after = rest.split(MANAGED_END, 1)
            return f"{before}{managed_block}{after}"
        if existing_body.strip():
            return f"{managed_block}\n\n{existing_body.lstrip()}"
        return f"{managed_block}\n"

    def write_note(
        self,
        paper_id: str,
        title: str,
        doc_path: str,
        claims: List[ScientificClaim],
        spans: List[EvidenceSpan],
        concepts: List[CanonicalConcept],
        quality_report: Optional[ParseQualityReport] = None,
        gems: Optional[List[str]] = None,
        caveats: Optional[List[str]] = None,
        year: Optional[int] = None,
    ) -> Path:
        """Tạo mới hoặc cập nhật Literature Note mà giữ nguyên ghi chú & YAML của người dùng."""
        note_path = self.notes_dir / f"{_slugify(paper_id)}.md"
        existing_meta: Dict[str, Any] = {}
        existing_body = ""
        if note_path.exists():
            existing_meta, existing_body = _split_frontmatter(note_path.read_text(encoding="utf-8"))

        existing_meta.setdefault("title", title)
        existing_meta.setdefault("tags", ["literature-note"])
        existing_meta["ds_paper_id"] = paper_id
        existing_meta["ds_title"] = title
        existing_meta["ds_year"] = year or existing_meta.get("ds_year", 2026)
        existing_meta["ds_doc_path"] = Path(doc_path).name if doc_path else ""
        existing_meta["ds_parse_quality"] = bool(quality_report.passed_gate) if quality_report else True
        existing_meta["ds_claims_count"] = len(claims)
        existing_meta["ds_caveats_count"] = len(caveats or [])
        existing_meta["ds_concepts"] = [c.preferred_en for c in concepts]

        spans_by_id = {sp.evidence_id: sp for sp in spans}
        managed = self._build_managed_body(
            title, doc_path, quality_report, claims, spans_by_id, concepts, gems=gems, caveats=caveats
        )
        merged_body = self._merge_managed_region(existing_body, managed)
        yaml_str = yaml.safe_dump(existing_meta, allow_unicode=True, sort_keys=False).strip()
        full_content = f"---\n{yaml_str}\n---\n\n{merged_body.rstrip()}\n"

        tmp_path = note_path.with_name(f".{note_path.name}.tmp")
        tmp_path.write_text(full_content, encoding="utf-8")
        os.replace(str(tmp_path), str(note_path))
        return note_path
