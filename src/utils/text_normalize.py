"""
src/utils/text_normalize.py — Chuẩn hóa Unicode NFC, ligature PDF và gạch nối cuối dòng.
Dùng chung cho bộ kiểm định EvidenceSpan grounding và Dynamic Concept Hub.
"""
import hashlib
import re
import unicodedata
import uuid
from typing import Tuple

SCHOLAR_UUID_NAMESPACE = uuid.UUID("6f3e2d74-8b5a-4f3b-9e6a-1c2d3e4f5a6b")

_LIGATURE_MAP = {
    "\ufb00": "ff",
    "\ufb01": "fi",
    "\ufb02": "fl",
    "\ufb03": "ffi",
    "\ufb04": "ffl",
    "\u2013": "-",
    "\u2014": "-",
    "\u2018": "'",
    "\u2019": "'",
    "\u201c": '"',
    "\u201d": '"',
    "\u00a0": " ",
}

_LIGATURE_TABLE = str.maketrans(_LIGATURE_MAP)


def normalize_for_matching(text: str) -> str:
    """
    Chuẩn hóa văn bản học thuật Anh–Việt để đối chiếu trích dẫn chính xác:
      1. Chuẩn hóa Unicode về dạng NFC.
      2. Mở rộng ligature PDF (ﬁ -> fi, ﬂ -> fl) và dấu ngoặc/gạch ngang.
      3. Nối từ bị ngắt gạch nối qua xuống dòng ("re-\\ntrieval" -> "retrieval").
      4. Gom khoảng trắng liên tiếp về 1 dấu cách đơn.
    """
    if not text:
        return ""
    nfc = unicodedata.normalize("NFC", text)
    expanded = nfc.translate(_LIGATURE_TABLE)
    dehyphenated = re.sub(r"([A-Za-zÀ-ỹ])-\s*\r?\n\s*([A-Za-zÀ-ỹ])", r"\1\2", expanded)
    collapsed = re.sub(r"\s+", " ", dehyphenated).strip()
    return collapsed


def build_normalized_with_index_map(raw_text: str) -> Tuple[str, list[int]]:
    """
    Chuẩn hóa `raw_text` về dạng NFC + ligature mở rộng + gộp khoảng trắng,
    đồng thời trả về bảng ánh xạ chỉ số ký tự [norm_idx] -> raw_idx để tính offset gốc.
    """
    if not raw_text:
        return "", []
    # Dehyphenate while keeping original indices approximate on raw_text
    norm_chars: list[str] = []
    index_map: list[int] = []
    prev_space = True
    i = 0
    n = len(raw_text)
    while i < n:
        ch = unicodedata.normalize("NFC", raw_text[i])
        if ch in _LIGATURE_MAP:
            rep = _LIGATURE_MAP[ch]
            for rc in rep:
                norm_chars.append(rc)
                index_map.append(i)
            prev_space = False
            i += 1
            continue
        # Handle line-break hyphenation: "word-\n  next"
        if ch == "-" and i + 1 < n and raw_text[i + 1] in ("\r", "\n"):
            j = i + 1
            while j < n and raw_text[j] in ("\r", "\n", " ", "\t"):
                j += 1
            if i > 0 and j < n and raw_text[i - 1].isalpha() and raw_text[j].isalpha():
                i = j
                continue
        if ch.isspace():
            if not prev_space:
                norm_chars.append(" ")
                index_map.append(i)
                prev_space = True
        else:
            norm_chars.append(ch)
            index_map.append(i)
            prev_space = False
        i += 1

    norm_str = "".join(norm_chars).strip()
    if norm_chars and norm_chars[-1] == " " and index_map:
        index_map.pop()
    return norm_str, index_map


def deterministic_chunk_uuid(
    paper_key: str,
    chunk_type: str,
    section_role: str,
    text: str,
    occurrence: int = 0,
) -> str:
    """Sinh UUIDv5 ổn định cho chunk/parent dựa trên paper_key + section_role + content_hash."""
    norm_hash = hashlib.sha1(normalize_for_matching(text or "").encode("utf-8")).hexdigest()[:16]
    raw_key = f"{paper_key}|{chunk_type}|{section_role}|{norm_hash}|{occurrence}"
    return str(uuid.uuid5(SCHOLAR_UUID_NAMESPACE, raw_key))
