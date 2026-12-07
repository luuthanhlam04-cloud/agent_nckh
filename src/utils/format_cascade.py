"""
src/utils/format_cascade.py — Thác nạp tài liệu 4 định dạng (HTML -> DOCX -> PDF 2-col -> TXT Regex)
và cổng kiểm định chất lượng ParseQualityReport.
"""
import hashlib
import logging
import re
import uuid
from collections import Counter
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import fitz
from docx import Document as DocxDocument
from lxml import html as lxml_html

from src.core.contracts.evidence import ExtractionMethod, ParseQualityReport, SectionRole
from src.shared.rag_config import get_rag_config
from src.utils.text_normalize import deterministic_chunk_uuid, normalize_for_matching

logger = logging.getLogger("FormatCascade")

_CORE_SECTIONS: frozenset[SectionRole] = frozenset(
    {"abstract", "introduction", "methodology", "experiments", "results", "limitations"}
)

_SECTION_PATTERNS: Tuple[Tuple[re.Pattern[str], SectionRole], ...] = (
    (re.compile(r"\b(abstract|tóm tắt|summary)\b", re.IGNORECASE), "abstract"),
    (re.compile(r"\b(introductions?|giới thiệu|mở đầu|đặt vấn đề)\b", re.IGNORECASE), "introduction"),
    (re.compile(r"\b(related works?|background|literature reviews?|tổng quan|cơ sở lý thuyết)\b", re.IGNORECASE), "related_work"),
    (re.compile(r"\b(methods?|methodology|approach(?:es)?|frameworks?|architectures?|phương pháp|mô hình đề xuất)\b", re.IGNORECASE), "methodology"),
    (re.compile(r"\b(experiments?|experimental setups?|evaluations?|implementations?|thực nghiệm|thí nghiệm|cài đặt)\b", re.IGNORECASE), "experiments"),
    (re.compile(r"\b(results?|findings?|analyses|analysis|ablations?|kết quả|phân tích)\b", re.IGNORECASE), "results"),
    (re.compile(r"\b(limitations?|threats?|future works?|conclusions?|discussions?|hạn chế|kết luận|thảo luận)\b", re.IGNORECASE), "limitations"),
    (re.compile(r"\b(appendi(?:x|ces)|supplementary|phụ lục)\b", re.IGNORECASE), "appendix"),
)

_TXT_HEADING_RE = re.compile(
    r"^(?:#{1,3}\s+(.+)|(?:\d+(?:\.\d+){0,2}|[IVX]{1,5})\.\s+([A-ZÀ-Ỹ][^\n]{2,90})|"
    r"(Abstract|Introduction|Related Work|Methodology|Method|Experiments|Results|"
    r"Limitations|Conclusion|References|Tóm tắt|Giới thiệu|Phương pháp|Thực nghiệm|Kết quả|Hạn chế|Kết luận)\s*:?)\s*$",
    re.IGNORECASE,
)


def normalize_section_role(section_title: str) -> SectionRole:
    """Ánh xạ tiêu đề mục tự do (EN/VI) sang vai trò chuẩn hóa SectionRole."""
    title = (section_title or "").strip()
    if not title:
        return "other"
    for pattern, role in _SECTION_PATTERNS:
        if pattern.search(title):
            return role
    return "other"


def compute_document_version(file_path: str) -> str:
    """Tính SHA-1 16 ký tự từ nội dung file để phát hiện tài liệu bị sửa."""
    try:
        data = Path(file_path).read_bytes()
        return hashlib.sha1(data).hexdigest()[:16]
    except OSError:
        return "unknown_ver"


def derive_paper_id(file_path: str) -> str:
    """Lấy paper_id ổn định từ tên file (hoặc mã arXiv nếu có)."""
    stem = Path(file_path).stem
    m = re.search(r"(\d{4}\.\d{4,5}(?:v\d+)?)", stem)
    return m.group(1) if m else re.sub(r"[^A-Za-z0-9._-]+", "_", stem)[:64]


def _make_parent_child_chunks(
    blocks: List[Dict[str, Any]],
    file_path: str,
    extraction_method: ExtractionMethod,
    chunk_fn: Callable[..., List[Dict[str, Any]]],
    page_default: int = 0,
) -> List[Dict[str, Any]]:
    paper_id = derive_paper_id(file_path)
    doc_ver = compute_document_version(file_path)
    all_chunks: List[Dict[str, Any]] = []

    for idx, blk in enumerate(blocks):
        text = (blk.get("text") or "").strip()
        if len(text) < 40:
            continue
        sec_title = blk.get("section_title", "General") or "General"
        sec_role = blk.get("section_role") or normalize_section_role(sec_title)
        page = int(blk.get("page", page_default))
        parent_id = deterministic_chunk_uuid(paper_id, "parent", sec_role, text, idx)
        base_meta = {
            "paper_id": paper_id,
            "document_version": doc_ver,
            "doc_path": str(file_path),
            "section_title": sec_title,
            "section_role": sec_role,
            "extraction_method": extraction_method,
        }
        all_chunks.append(
            {
                "text": text,
                "source": str(file_path),
                "page": page,
                "metadata": {**base_meta, "chunk_type": "parent", "chunk_id": parent_id},
            }
        )
        children = chunk_fn(
            text=text,
            source=str(file_path),
            page=page,
            metadata={**base_meta, "chunk_type": "child", "parent_id": parent_id},
            section_title=sec_title,
        )
        all_chunks.extend(children)
    return all_chunks


def extract_html_sections(file_path: str) -> List[Dict[str, Any]]:
    """Tầng 1: Bóc cây DOM h1..h3/p/table từ HTML/ar5iv cục bộ."""
    raw = Path(file_path).read_text(encoding="utf-8", errors="ignore")
    tree = lxml_html.fromstring(raw)
    sections: List[Dict[str, Any]] = []
    cur_title = "Abstract"
    cur_buf: List[str] = []

    for el in tree.iter("h1", "h2", "h3", "p", "table"):
        tag = str(el.tag).lower()
        txt = normalize_for_matching(" ".join(el.itertext()))
        if not txt:
            continue
        if tag in ("h1", "h2", "h3"):
            if cur_buf:
                sections.append(
                    {
                        "section_title": cur_title,
                        "section_role": normalize_section_role(cur_title),
                        "text": "\n\n".join(cur_buf),
                        "page": 0,
                    }
                )
                cur_buf = []
            cur_title = txt[:140]
        else:
            cur_buf.append(txt)

    if cur_buf:
        sections.append(
            {
                "section_title": cur_title,
                "section_role": normalize_section_role(cur_title),
                "text": "\n\n".join(cur_buf),
                "page": 0,
            }
        )
    return sections


def extract_docx_sections(file_path: str) -> List[Dict[str, Any]]:
    """Tầng 2: Bóc Heading styles + paragraphs từ file DOCX."""
    doc = DocxDocument(file_path)
    sections: List[Dict[str, Any]] = []
    cur_title = "General"
    cur_buf: List[str] = []

    for para in doc.paragraphs:
        txt = para.text.strip()
        if not txt:
            continue
        style_name = getattr(para.style, "name", "") or ""
        if style_name.lower().startswith("heading"):
            if cur_buf:
                sections.append(
                    {
                        "section_title": cur_title,
                        "section_role": normalize_section_role(cur_title),
                        "text": "\n\n".join(cur_buf),
                        "page": 0,
                    }
                )
                cur_buf = []
            cur_title = txt[:140]
        else:
            cur_buf.append(txt)

    if cur_buf:
        sections.append(
            {
                "section_title": cur_title,
                "section_role": normalize_section_role(cur_title),
                "text": "\n\n".join(cur_buf),
                "page": 0,
            }
        )
    return sections


def extract_txt_sections(file_path: str) -> List[Dict[str, Any]]:
    """Tầng 4: Tái tạo cây Section từ file TXT/MD bằng regex đề mục song ngữ."""
    raw = Path(file_path).read_text(encoding="utf-8", errors="ignore")
    sections: List[Dict[str, Any]] = []
    cur_title = "General"
    cur_buf: List[str] = []

    for line in raw.splitlines():
        stripped = line.strip()
        m = _TXT_HEADING_RE.match(stripped)
        if m:
            if cur_buf:
                sections.append(
                    {
                        "section_title": cur_title,
                        "section_role": normalize_section_role(cur_title),
                        "text": "\n".join(cur_buf).strip(),
                        "page": 0,
                    }
                )
                cur_buf = []
            cur_title = next(g for g in m.groups() if g).strip()
        else:
            cur_buf.append(line)

    if cur_buf:
        sections.append(
            {
                "section_title": cur_title,
                "section_role": normalize_section_role(cur_title),
                "text": "\n".join(cur_buf).strip(),
                "page": 0,
            }
        )
    return sections


def sort_pdf_blocks_column_aware(page: fitz.Page) -> List[Dict[str, Any]]:
    """Tầng 3: Sắp xếp block PDF theo cột (2 cột đọc cột trái xong cột phải) + nhận diện heading."""
    raw = page.get_text("dict", flags=fitz.TEXT_PRESERVE_WHITESPACE)
    mid_x = page.rect.width * 0.45 if page.rect else 280.0
    sizes: List[float] = []
    items: List[Dict[str, Any]] = []

    for block in raw.get("blocks", []):
        if block.get("type") != 0:
            continue
        bbox = block.get("bbox", (0, 0, 0, 0))
        lines_txt: List[str] = []
        line_sizes: List[float] = []
        for line in block.get("lines", []):
            spans = [s for s in line.get("spans", []) if s.get("text", "").strip()]
            if not spans:
                continue
            txt = " ".join(s["text"].strip() for s in spans).strip()
            sz = max(float(s.get("size", 0.0)) for s in spans)
            if sz > 0:
                sizes.append(sz)
            lines_txt.append(txt)
            line_sizes.append(sz)
        if not lines_txt:
            continue
        full_blk = " ".join(lines_txt).strip()
        avg_sz = sum(line_sizes) / len(line_sizes) if line_sizes else 0.0
        col = 0 if (bbox[0] < mid_x and bbox[2] < page.rect.width * 0.62) else (1 if bbox[0] >= mid_x else 0)
        items.append({"text": full_blk, "x0": bbox[0], "y0": bbox[1], "col": col, "font_size": avg_sz})

    if not items:
        return [{"text": page.get_text("text"), "is_heading": False, "font_size": 0.0, "y0": 0.0}]

    sorted_sizes = sorted(sizes) if sizes else [10.0]
    heading_thresh = sorted_sizes[len(sorted_sizes) // 2] * 1.18
    two_col = any(it["col"] == 0 for it in items) and any(it["col"] == 1 for it in items)
    if two_col:
        items.sort(key=lambda b: (b["col"], round(b["y0"], 1)))
    else:
        items.sort(key=lambda b: (round(b["y0"], 1), b["x0"]))

    for it in items:
        it["is_heading"] = (it["font_size"] >= heading_thresh and len(it["text"]) < 180) or bool(
            _TXT_HEADING_RE.match(it["text"])
        )
    return items


def find_repeated_edge_lines(page_blocks_list: List[List[Dict[str, Any]]], ratio: float = 0.60) -> set[str]:
    """Phát hiện header/footer lặp lại trên >= ratio số trang để cắt bỏ."""
    if len(page_blocks_list) < 2:
        return set()
    counts: Counter[str] = Counter()
    for blks in page_blocks_list:
        if not blks:
            continue
        candidates = {blks[0]["text"].strip(), blks[-1]["text"].strip()}
        for c in candidates:
            if 1 <= len(c) <= 120:
                counts[c] += 1
    min_pages = max(2, int(len(page_blocks_list) * ratio))
    return {txt for txt, cnt in counts.items() if cnt >= min_pages}


def evaluate_parse_quality(
    paper_id: str,
    chunks: List[Dict[str, Any]],
    page_mapping_preserved: bool = True,
) -> ParseQualityReport:
    """Đánh giá tỷ lệ ký tự sạch và độ phủ SectionRole trước khi nạp vào Claim Graph."""
    cfg = get_rag_config().parse_gate
    joined = " ".join(c.get("text", "") for c in chunks)
    total_chars = max(1, len(joined))
    clean_chars = sum(1 for ch in joined if ch.isalnum() or ch.isspace() or ch in ".,;:?!()-/%[]\"'")
    clean_ratio = round(clean_chars / total_chars, 4)

    roles = {c.get("metadata", {}).get("section_role", "other") for c in chunks}
    section_coverage_ok = bool(roles & _CORE_SECTIONS) or not cfg.require_sections
    warnings: List[str] = []
    if clean_ratio < cfg.min_clean_ratio:
        warnings.append(f"char_clean_ratio={clean_ratio:.2f} < {cfg.min_clean_ratio:.2f}")
    if not section_coverage_ok:
        warnings.append("Thiếu các đề mục trục (Abstract/Intro/Method/Results)")
    if not chunks:
        warnings.append("Không tách được chunk hợp lệ")

    passed = bool(chunks) and clean_ratio >= cfg.min_clean_ratio and section_coverage_ok
    return ParseQualityReport(
        paper_id=paper_id,
        section_coverage_ok=section_coverage_ok,
        char_clean_ratio=clean_ratio,
        page_mapping_preserved=page_mapping_preserved,
        warnings=tuple(warnings),
        passed_gate=passed,
    )
