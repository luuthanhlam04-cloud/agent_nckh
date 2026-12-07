"""
parser.py — Tầng Bóc tách Tài liệu Học thuật (PDF 2-col, PPTX, HTML, DOCX, TXT).
"""
import logging
import os
import re
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import fitz
import google.genai as genai
from google.genai import types as genai_types

from src.core.interfaces import IParser
from src.shared.config import GEMINI_API_KEY
from src.shared.rag_config import get_rag_config
from src.utils.format_cascade import (
    _make_parent_child_chunks,
    compute_document_version,
    derive_paper_id,
    evaluate_parse_quality,
    extract_docx_sections,
    extract_html_sections,
    extract_txt_sections,
    find_repeated_edge_lines,
    normalize_section_role,
    sort_pdf_blocks_column_aware,
)
from src.utils.text_normalize import deterministic_chunk_uuid

try:
    from pptx import Presentation

    PPTX_AVAILABLE = True
except ImportError:
    PPTX_AVAILABLE = False
    Presentation = None  # type: ignore

logger = logging.getLogger("Parser")

MIN_CHUNK_CHARS = 80
MAX_CHUNK_CHARS = 600
CHUNK_OVERLAP_CHARS = 150
PPTX_SLEEP_SECONDS = 4


def _build_chunk_dict(text: str, source: str, page: int, metadata: Optional[Dict], section_title: str) -> Dict[str, Any]:
    return {
        "text": text,
        "source": source,
        "page": page,
        "metadata": {
            **(metadata or {}),
            "section_title": section_title,
            "section_role": normalize_section_role(section_title),
        },
    }


def _flush_or_overlap(
    buffer: str, para: str, source: str, page: int, metadata: Optional[Dict], current_section: str, chunks: List[Dict[str, Any]]
) -> str:
    if len(buffer) + len(para) + 2 < MAX_CHUNK_CHARS:
        return (buffer + "\n\n" + para).strip() if buffer else para
    if len(buffer) < MIN_CHUNK_CHARS:
        return (buffer + "\n\n" + para).strip() if buffer else para

    chunks.append(_build_chunk_dict(buffer, source, page, metadata, current_section))
    if len(buffer) > CHUNK_OVERLAP_CHARS:
        overlap = buffer[-CHUNK_OVERLAP_CHARS:]
        sp = overlap.find(" ")
        if sp != -1 and sp < len(overlap) - 1:
            overlap = overlap[sp + 1 :]
        return (overlap + "\n\n" + para).strip()
    return para


def chunk_by_paragraph(
    text: str,
    source: str,
    page: int = 0,
    metadata: Optional[Dict] = None,
    section_title: str = "",
) -> List[Dict[str, Any]]:
    """Cắt văn bản thành chunk nhỏ theo ranh giới Heading Markdown (# ## ###) và đoạn văn."""
    paragraphs = re.split(r"\n{2,}|(?=^#{1,3}\s)", text, flags=re.MULTILINE)
    chunks: List[Dict[str, Any]] = []
    buffer = ""
    current_section = section_title

    for para in paragraphs:
        para = para.strip()
        if not para:
            continue
        heading_match = re.match(r"^(#{1,3})\s+(.+?)(?:\n|$)", para)
        if heading_match:
            if buffer and len(buffer) >= MIN_CHUNK_CHARS:
                chunks.append(_build_chunk_dict(buffer, source, page, metadata, current_section))
            buffer = ""
            current_section = heading_match.group(2).strip()
            para = para[heading_match.end() :].strip()
            if not para:
                continue
        buffer = _flush_or_overlap(buffer, para, source, page, metadata, current_section, chunks)

    if buffer and len(buffer) >= MIN_CHUNK_CHARS:
        chunks.append(_build_chunk_dict(buffer, source, page, metadata, current_section))
    return chunks


def _extract_blocks_with_headings(page: "fitz.Page", file_name: str) -> List[Dict[str, Any]]:
    """Đọc trang PDF theo bố cục cột & phát hiện heading."""
    try:
        return sort_pdf_blocks_column_aware(page)
    except Exception as e:
        logger.warning("[PDFParser] Fallback plain text cho '%s': %s", file_name, e)
        return [{"text": page.get_text("text"), "is_heading": False, "font_size": 0.0}]


class PDFParser(IParser):
    """Bóc tách tài liệu PDF có sắp cột, lọc header/footer lặp và gắn Evidence metadata."""

    def supported_extensions(self) -> List[str]:
        return [".pdf"]

    def _build_page_chunks(
        self,
        blocks: List[Dict[str, Any]],
        edge_noise: set[str],
        pdf_path: str,
        page_num: int,
        total_pages: int,
        current_section: str,
        paper_meta: Tuple[str, str],
    ) -> Tuple[List[Dict[str, Any]], str]:
        page_lines: List[str] = []
        for blk in blocks:
            txt = (blk.get("text") or "").strip()
            min_len = 3 if blk.get("is_heading") else 10
            if not txt or len(txt) < min_len or txt in edge_noise:
                continue
            if blk.get("is_heading"):
                page_lines.append(f"## {txt}")
                current_section = txt
            else:
                page_lines.append(txt)

        cleaned_text = "\n\n".join(page_lines)
        if not cleaned_text or len(cleaned_text.strip()) < 50:
            return [], current_section

        paper_id, doc_ver = paper_meta
        sec_role = normalize_section_role(current_section)
        parent_id = deterministic_chunk_uuid(paper_id, "parent", sec_role, cleaned_text, page_num)
        shared = {
            "file_type": "pdf",
            "total_pages": total_pages,
            "paper_id": paper_id,
            "document_version": doc_ver,
            "doc_path": str(pdf_path),
            "extraction_method": "pymupdf_bbox",
        }
        parent_chunk = _build_chunk_dict(
            cleaned_text,
            str(pdf_path),
            page_num,
            {**shared, "chunk_type": "parent", "chunk_id": parent_id},
            current_section,
        )
        children = chunk_by_paragraph(
            text=cleaned_text,
            source=str(pdf_path),
            page=page_num,
            metadata={**shared, "chunk_type": "child", "parent_id": parent_id},
            section_title=current_section,
        )
        return [parent_chunk, *children], current_section

    def parse(self, pdf_path: str) -> List[Dict[str, Any]]:
        """Bóc tách toàn bộ file PDF với đọc 2 cột và cắt header/footer lặp."""
        file_name = Path(pdf_path).name
        all_chunks: List[Dict[str, Any]] = []
        try:
            doc = fitz.open(pdf_path)
            raw_pages = [_extract_blocks_with_headings(page, file_name) for page in doc]
            edge_noise = find_repeated_edge_lines(
                raw_pages, ratio=get_rag_config().parse_gate.header_footer_repeat_ratio
            )
            paper_meta = (derive_paper_id(pdf_path), compute_document_version(pdf_path))
            current_section = ""
            total_pages = len(doc)
            for page_num, blocks in enumerate(raw_pages, start=1):
                page_chunks, current_section = self._build_page_chunks(
                    blocks, edge_noise, pdf_path, page_num, total_pages, current_section, paper_meta
                )
                all_chunks.extend(page_chunks)
            doc.close()
        except Exception as e:
            logger.error("[PDFParser] Lỗi khi bóc tách '%s': %s", file_name, e)
        return all_chunks


class PPTXParser(IParser):
    """Bóc tách file Slide PowerPoint (Shapes + optional Gemini cleanup)."""

    USE_VISION_MODE = False
    GEMINI_PROMPT_TEXT = (
        "Bạn là trợ lý học thuật. Hãy làm sạch và giữ lại nội dung học thuật quan trọng của slide "
        "dưới dạng plain text."
    )

    def __init__(self) -> None:
        self._client = None
        if not GEMINI_API_KEY or "điền" in GEMINI_API_KEY.lower():
            logger.warning("[PPTXParser] Thiếu GEMINI_API_KEY. Sẽ chỉ dùng text thô từ shapes.")
        else:
            self._client = genai.Client(api_key=GEMINI_API_KEY)

    def supported_extensions(self) -> List[str]:
        return [".pptx"]

    def _clean_slide_text(self, slide_idx: int, raw_slide_text: str) -> str:
        if not self._client:
            return raw_slide_text
        try:
            prompt = f"{self.GEMINI_PROMPT_TEXT}\n\nNỘI DUNG SLIDE {slide_idx}:\n{raw_slide_text}"
            resp = self._client.models.generate_content(
                model="gemini-2.5-flash",
                contents=prompt,
                config=genai_types.GenerateContentConfig(temperature=0.1, max_output_tokens=1024),
            )
            return resp.text.strip()
        except Exception as e:
            logger.warning("[PPTXParser] Gemini lỗi slide %d: %s", slide_idx, e)
            return raw_slide_text

    def parse(self, pptx_path: str) -> List[Dict[str, Any]]:
        """Bóc tách toàn bộ file PPTX."""
        if not PPTX_AVAILABLE:
            logger.error("[PPTXParser] Thiếu thư viện python-pptx.")
            return []
        prs = Presentation(pptx_path)
        all_chunks: List[Dict[str, Any]] = []
        total_slides = len(prs.slides)
        for idx, slide in enumerate(prs.slides, start=1):
            raw = "\n".join(s.text.strip() for s in slide.shapes if hasattr(s, "text") and s.text.strip())
            if raw.strip():
                text = self._clean_slide_text(idx, raw)
                if len(text.strip()) >= 30:
                    all_chunks.extend(
                        chunk_by_paragraph(text=text, source=str(pptx_path), page=idx, metadata={"file_type": "pptx", "total_slides": total_slides})
                    )
            if self._client and idx < total_slides:
                time.sleep(PPTX_SLEEP_SECONDS)
        return all_chunks


class HTMLParser(IParser):
    def supported_extensions(self) -> List[str]:
        return [".html", ".htm"]

    def parse(self, file_path: str) -> List[Dict[str, Any]]:
        return _make_parent_child_chunks(extract_html_sections(file_path), file_path, "html_lxml", chunk_by_paragraph)


class DOCXParser(IParser):
    def supported_extensions(self) -> List[str]:
        return [".docx"]

    def parse(self, file_path: str) -> List[Dict[str, Any]]:
        return _make_parent_child_chunks(extract_docx_sections(file_path), file_path, "docx_xml", chunk_by_paragraph)


class TXTParser(IParser):
    def supported_extensions(self) -> List[str]:
        return [".txt", ".md"]

    def parse(self, file_path: str) -> List[Dict[str, Any]]:
        return _make_parent_child_chunks(extract_txt_sections(file_path), file_path, "txt_regex", chunk_by_paragraph)


class ParserRegistry:
    """Bảng đăng ký parser theo đuôi file."""

    _parsers: Dict[str, IParser] = {}

    @classmethod
    def register(cls, parser: IParser) -> None:
        """Đăng ký một IParser theo các phần mở rộng được hỗ trợ."""
        for ext in parser.supported_extensions():
            cls._parsers[ext.lower()] = parser

    @classmethod
    def get(cls, file_path: str) -> Optional[IParser]:
        """Trả về parser phù hợp cho đường dẫn file."""
        ext = Path(file_path).suffix.lower()
        parser = cls._parsers.get(ext)
        if parser is None:
            logger.warning("[Parser] Định dạng không hỗ trợ: '%s'. Bỏ qua file.", ext)
        return parser


for _p in (PDFParser(), PPTXParser(), HTMLParser(), DOCXParser(), TXTParser()):
    ParserRegistry.register(_p)


class NCKHParser(IParser):
    """Parser đặc thù theo ADR-002."""

    def supported_extensions(self) -> List[str]:
        return [".nckh.pdf"]

    def parse(self, file_path: str) -> List[Dict[str, Any]]:
        doc = fitz.open(file_path)
        full_text = "\n".join(page.get_text("text") for page in doc)
        doc.close()
        chunks: List[Dict[str, Any]] = []
        for p in chunk_by_paragraph(full_text, source=file_path, page=0):
            words = p["text"].split()
            for j in range(0, len(words), 40):
                child = " ".join(words[j : j + 40])
                if len(child) > 50:
                    chunks.append({"text": child, "parent_text": p["text"], "source": file_path, "page": 0, "section": p.get("section", ""), "type": "child_chunk"})
        return chunks


ParserRegistry.register(NCKHParser())


def parse_document(file_path: str) -> List[Dict[str, Any]]:
    """Tiện ích gọi parser phù hợp theo đuôi file."""
    parser = ParserRegistry.get(file_path)
    return parser.parse(file_path) if parser else []


def parse_with_quality_gate(file_path: str) -> Tuple[List[Dict[str, Any]], Any]:
    """Parse tài liệu qua thác định dạng và trả về (chunks, ParseQualityReport)."""
    chunks = parse_document(file_path)
    ext = Path(file_path).suffix.lower()
    report = evaluate_parse_quality(
        paper_id=derive_paper_id(file_path),
        chunks=chunks,
        page_mapping_preserved=(ext == ".pdf"),
    )
    return chunks, report
