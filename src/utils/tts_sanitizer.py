"""
src/utils/tts_sanitizer.py — Chuẩn hóa LaTeX, ký hiệu toán, trích dẫn & ngắt mệnh đề đầu cho TTS.
"""
import re
from typing import List

_LATEX_SYMBOLS = {
    r"\alpha": "alpha",
    r"\beta": "beta",
    r"\gamma": "gamma",
    r"\delta": "delta",
    r"\epsilon": "epsilon",
    r"\theta": "theta",
    r"\lambda": "lambda",
    r"\sigma": "sigma",
    r"\mu": "muy",
    r"\pi": "pi",
    r"\leq": " nhỏ hơn hoặc bằng ",
    r"\geq": " lớn hơn hoặc bằng ",
    r"\approx": " xấp xỉ ",
    r"\neq": " khác ",
    r"\times": " nhân ",
    r"\cdot": " nhân ",
    r"\sum": " tổng ",
    r"\infty": " vô cực ",
}


def sanitize_for_tts(text: str) -> str:
    """Làm sạch công thức LaTeX, URL, mã trích dẫn và Markdown trước khi đưa vào TTS."""
    if not text:
        return ""
    s = text.strip()
    # [label](url) -> label ; raw URL -> "đường dẫn tham khảo"
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
    s = re.sub(r"https?://\S+", "đường dẫn tham khảo", s)
    # Strip academic numeric citations [1], [12, 15]
    s = re.sub(r"\[\s*\d+(?:\s*,\s*\d+)*\s*\]", "", s)
    # Convert \frac{a}{b} -> a phần b
    s = re.sub(r"\\frac\{([^{}]+)\}\{([^{}]+)\}", r"\1 phần \2", s)
    for cmd, spoken in _LATEX_SYMBOLS.items():
        s = s.replace(cmd, spoken)
    s = re.sub(r"\$\$?", "", s)
    s = re.sub(r"[\\{}*_#`~>]", " ", s)
    s = re.sub(r"(\d{1,2})/(\d{1,2})/(\d{4})", r"ngày \1 tháng \2 năm \3", s)
    return re.sub(r"\s+", " ", s).strip()


def split_first_clause(sentence: str, min_chars: int = 25) -> List[str]:
    """Tách câu mở đầu dài tại dấu ', ; :' đầu tiên sau min_chars để giảm TTFC."""
    clean = (sentence or "").strip()
    if len(clean) <= min_chars + 12:
        return [clean] if clean else []
    for idx in range(min_chars, len(clean) - 10):
        if clean[idx] in (",", ";", ":"):
            head = clean[: idx + 1].strip()
            tail = clean[idx + 1 :].strip()
            if head and tail:
                return [head, tail]
    return [clean]
