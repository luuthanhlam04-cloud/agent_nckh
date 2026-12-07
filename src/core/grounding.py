"""
src/core/grounding.py — Bộ kiểm định tất định 3 tầng cho EvidenceSpan (Hậu trích xuất M6).
Ưu tiên: exact match -> normalized match (NFC/ligature/hyphen) -> fuzzy window match (difflib >= 0.92).
"""
import difflib
from typing import Any, Dict, Optional, Sequence, Tuple

from src.core.contracts.evidence import (
    EvidenceSpan,
    ExtractionMethod,
    GroundingMethod,
    SectionRole,
    make_evidence_id,
)
from src.utils.text_normalize import build_normalized_with_index_map, normalize_for_matching


def _find_exact_offsets(parent_text: str, quote: str) -> Optional[Tuple[int, int]]:
    idx = parent_text.find(quote)
    if idx != -1:
        return idx, idx + len(quote)
    return None


def _find_normalized_offsets(parent_text: str, quote: str) -> Optional[Tuple[int, int]]:
    norm_parent, idx_map = build_normalized_with_index_map(parent_text)
    norm_quote = normalize_for_matching(quote)
    if not norm_parent or not norm_quote or not idx_map:
        return None
    pos = norm_parent.lower().find(norm_quote.lower())
    if pos == -1:
        return None
    start_raw = idx_map[pos]
    end_norm_idx = min(pos + len(norm_quote) - 1, len(idx_map) - 1)
    end_raw = idx_map[end_norm_idx] + 1
    return start_raw, end_raw


def _find_fuzzy_offsets(
    parent_text: str, quote: str, min_ratio: float
) -> Optional[Tuple[int, int]]:
    norm_parent, idx_map = build_normalized_with_index_map(parent_text)
    norm_quote = normalize_for_matching(quote)
    if not norm_parent or not norm_quote or not idx_map:
        return None

    q_len = len(norm_quote)
    p_len = len(norm_parent)
    if q_len < 12 or p_len < q_len // 2:
        return None

    matcher = difflib.SequenceMatcher(None, norm_parent.lower(), norm_quote.lower(), autojunk=False)
    best_match = matcher.find_longest_match(0, p_len, 0, q_len)
    if best_match.size == 0:
        return None

    est_start = max(0, best_match.a - best_match.b)
    est_end = min(p_len, est_start + q_len)
    candidate = norm_parent[est_start:est_end]
    ratio = difflib.SequenceMatcher(None, candidate.lower(), norm_quote.lower()).ratio()
    if ratio < min_ratio:
        return None

    start_raw = idx_map[est_start]
    end_raw = idx_map[min(est_end - 1, len(idx_map) - 1)] + 1
    return start_raw, end_raw


def verify_and_build_span(
    verbatim_quote: str,
    parent_text: str,
    paper_id: str,
    document_version: str,
    doc_path: str,
    chunk_id: str,
    page: int,
    section_role: SectionRole,
    section_title: str,
    extraction_method: ExtractionMethod = "pymupdf_bbox",
    child_chunk_ids: Sequence[str] = (),
    expected_page: Optional[int] = None,
    expected_section_role: Optional[SectionRole] = None,
    fuzzy_min: float = 0.92,
) -> Optional[EvidenceSpan]:
    """
    Kiểm chứng câu trích dẫn `verbatim_quote` tồn tại trong `parent_text` và khớp metadata.
    Trả về EvidenceSpan nếu đạt, trả None nếu câu trích dẫn bịa hoặc lệch trang/mục.
    """
    quote_clean = (verbatim_quote or "").strip()
    if not quote_clean or not parent_text:
        return None
    if expected_page is not None and int(page) != int(expected_page):
        return None
    if expected_section_role is not None and section_role != expected_section_role:
        return None

    method: Optional[GroundingMethod] = None
    offsets = _find_exact_offsets(parent_text, quote_clean)
    if offsets is not None:
        method = "exact"
    else:
        offsets = _find_normalized_offsets(parent_text, quote_clean)
        if offsets is not None:
            method = "normalized"
        else:
            offsets = _find_fuzzy_offsets(parent_text, quote_clean, min_ratio=fuzzy_min)
            if offsets is not None:
                method = "fuzzy"

    if offsets is None or method is None:
        return None

    start_off, end_off = offsets
    ev_id = make_evidence_id(paper_id, document_version, chunk_id, start_off, end_off)
    return EvidenceSpan(
        evidence_id=ev_id,
        paper_id=paper_id,
        document_version=document_version,
        doc_path=doc_path,
        section_role=section_role,
        section_title=section_title,
        chunk_id=chunk_id,
        child_chunk_ids=tuple(child_chunk_ids),
        page=int(page),
        start_offset=start_off,
        end_offset=end_off,
        verbatim_quote=quote_clean,
        grounding_method=method,
        extraction_method=extraction_method,
    )
