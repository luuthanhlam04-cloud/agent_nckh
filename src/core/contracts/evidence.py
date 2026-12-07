"""
src/core/contracts/evidence.py — Hợp đồng Truy nguyên Bằng chứng (Evidence Backbone).
"""
import hashlib
from dataclasses import dataclass, field
from typing import Literal, Tuple

SectionRole = Literal[
    "abstract",
    "introduction",
    "related_work",
    "methodology",
    "experiments",
    "results",
    "limitations",
    "appendix",
    "other",
]

GroundingMethod = Literal["exact", "normalized", "fuzzy"]
ExtractionMethod = Literal["html_lxml", "docx_xml", "pymupdf_bbox", "txt_regex", "legacy"]


def make_evidence_id(
    paper_id: str,
    document_version: str,
    chunk_id: str,
    start_offset: int,
    end_offset: int,
) -> str:
    """Sinh mã băm SHA-1 tất định và ổn định cho EvidenceSpan."""
    raw = f"{paper_id}:{document_version}:{chunk_id}:{start_offset}:{end_offset}"
    return f"ev_{hashlib.sha1(raw.encode('utf-8')).hexdigest()[:16]}"


@dataclass(frozen=True)
class EvidenceSpan:
    """Đơn vị bằng chứng bất biến trỏ chính xác về parent_text gốc."""

    evidence_id: str
    paper_id: str
    document_version: str
    doc_path: str
    section_role: SectionRole
    section_title: str
    chunk_id: str
    child_chunk_ids: Tuple[str, ...]
    page: int
    start_offset: int
    end_offset: int
    verbatim_quote: str
    grounding_method: GroundingMethod
    extraction_method: ExtractionMethod


@dataclass(frozen=True)
class ParseQualityReport:
    """Báo cáo kiểm định chất lượng parse tài liệu trước khi cho phép trích xuất đồ thị."""

    paper_id: str
    section_coverage_ok: bool
    char_clean_ratio: float
    page_mapping_preserved: bool
    warnings: Tuple[str, ...] = field(default_factory=tuple)
    passed_gate: bool = False
