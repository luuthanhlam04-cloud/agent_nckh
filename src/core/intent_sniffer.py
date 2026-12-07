"""
src/core/intent_sniffer.py

Hybrid Intent Sniffer & Vietnamese Stopword Stripper.
Tách biệt luồng Actionable Desktop Tools / Lệnh xác định khỏi luồng Research / RAG.
"""
import re
from dataclasses import dataclass
from typing import Any, Dict, Optional


@dataclass
class SniffResult:
    is_intercepted: bool
    intent: Optional[str] = None
    cleaned_slot: Optional[str] = None
    raw_query: str = ""
    confidence: float = 0.0
    action_type: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None
    needs_clarification: bool = False
    clarification_prompt: Optional[str] = None


class VietnameseStopwordStripper:
    """Bộ lọc từ đệm và hư từ văn nói tiếng Việt."""

    FILLERS = [
        r"^(\s*(ừm|ờ|à|ê|này|alo|xin chào|chào|bạn ơi|em ơi|agent ơi|bot ơi|nè)\b[\s,]*)+",
        r"\b(giùm|hộ|cho|tao|anh|em|tôi|mình|nhé|nha|với|đi|tí|chút|coi|xem|nghe|nào|được không|giúp)\b",
        r"\b(cái|chiếc|con|bài|video|clip|bài hát|bài gì|của|ở trên|trên)\b",
    ]

    @classmethod
    def clean_youtube_slot(cls, text: str) -> str:
        """Lọc sạch query tìm kiếm YouTube từ văn nói."""
        cleaned = re.sub(r"[.,:;!?…\-]+", " ", text)
        cleaned = re.sub(cls.FILLERS[0], " ", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(
            r"\b(mở|bật|phát|tìm|search|cho nghe|cho xem|xem|nghe)\s+"
            r"(youtube|ytb|nhạc|video|clip|bài hát|bài)?\b",
            " ",
            cleaned,
            flags=re.IGNORECASE,
        )
        cleaned = re.sub(r"\b(trên|ở)\s+(youtube|ytb)\b", " ", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\b(youtube|ytb)\b", " ", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(cls.FILLERS[1], " ", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(cls.FILLERS[2], " ", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\b(bài gì của|bài của|bài gì|bài|gì|của|ấy|đó|này)\b", " ", cleaned, flags=re.IGNORECASE)
        return re.sub(r"\s+", " ", cleaned).strip()

    @classmethod
    def clean_app_slot(cls, text: str) -> str:
        """Lọc tên ứng dụng từ câu lệnh mở app."""
        cleaned = re.sub(cls.FILLERS[0], "", text.strip(), flags=re.IGNORECASE)
        cleaned = re.sub(
            r"^(?:bạn hãy|hãy|bạn|làm ơn)?\s*"
            r"(?:mở ứng dụng|khởi động phần mềm|khởi động ứng dụng|bật phần mềm|"
            r"khởi chạy phần mềm|mở app|bật app|mở|bật|khởi động|khởi chạy)\s+",
            "",
            cleaned,
            flags=re.IGNORECASE,
        )
        cleaned = re.sub(cls.FILLERS[1], " ", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        lowered = cleaned.lower()
        if "vs code" in lowered or "vscode" in lowered or "visual studio code" in lowered:
            return "code"
        if "chrome" in lowered:
            return "chrome"
        if "notepad" in lowered:
            return "notepad"
        return cleaned


class HybridIntentSniffer:
    """Sniffer 3 lớp tách lọc Intent Desktop / Logic Tools vs RAG."""

    def __init__(self) -> None:
        self.stripper = VietnameseStopwordStripper()

    def _sniff_quick_commands(self, text: str, norm_text: str) -> Optional[SniffResult]:
        if any(
            p in norm_text
            for p in (
                "mấy giờ",
                "mấy giờ rồi",
                "bây giờ là mấy giờ",
                "xem giờ",
                "ngày bao nhiêu",
                "hôm nay ngày",
                "ngày mấy",
                "thứ mấy",
                "hôm nay là thứ",
            )
        ):
            return SniffResult(
                is_intercepted=True,
                intent="TIME_QUERY",
                action_type="get_time",
                raw_query=text,
                cleaned_slot="current_time",
                confidence=0.99,
            )

        if any(
            p in norm_text
            for p in ("copy câu vừa rồi", "sao chép câu vừa rồi", "copy câu trả lời", "sao chép lại")
        ):
            return SniffResult(
                is_intercepted=True,
                intent="NINJA_COPY",
                action_type="copy_last",
                raw_query=text,
                confidence=0.95,
            )
        return None

    def _sniff_research_and_memory(self, text: str, norm_text: str) -> Optional[SniffResult]:
        if any(
            p in norm_text
            for p in ("tra mạng", "tìm trên mạng", "tra google", "bỏ qua rag", "tra cứu internet", "tra mạng bắt buộc")
        ):
            payload = re.sub(
                r"^(?:bạn hãy|hãy)?\s*(?:tra mạng bắt buộc|tra mạng|tìm trên mạng|tra google|bỏ qua rag|tra cứu internet)\s*",
                "",
                text,
                flags=re.IGNORECASE,
            ).strip()
            return SniffResult(
                is_intercepted=True,
                intent="FORCE_WEB",
                action_type="force_web",
                raw_query=text,
                cleaned_slot=payload or text,
                confidence=0.95,
            )

        if any(p in norm_text for p in ("xuất ra word", "xuất file word", "tạo file word", "lưu thành word", "xuất docx")):
            payload = re.sub(
                r"^(?:bạn hãy|hãy)?\s*(?:xuất ra word|xuất file word|tạo file word|lưu thành word|xuất docx)\s*(?:báo cáo về|về)?\s*",
                "",
                text,
                flags=re.IGNORECASE,
            ).strip()
            return SniffResult(
                is_intercepted=True,
                intent="EXPORT_DOCX",
                action_type="export_docx",
                raw_query=text,
                cleaned_slot=payload or "Báo cáo chung",
                confidence=0.95,
            )

        if any(p in norm_text for p in ("lưu vào hồ sơ", "cập nhật hồ sơ", "xóa ghi nhớ", "nhớ giúp tôi", "quên ghi nhớ")):
            return SniffResult(
                is_intercepted=True,
                intent="MEMORY_CRUD",
                action_type="memory_crud",
                raw_query=text,
                cleaned_slot=text,
                confidence=0.94,
            )

        if any(p in norm_text for p in ("so sánh bài báo", "đối chiếu các bài", "mâu thuẫn giữa các bài")):
            return SniffResult(
                is_intercepted=True,
                intent="COMPARE_PAPERS",
                action_type="compare_papers",
                raw_query=text,
                cleaned_slot=text,
                confidence=0.92,
            )

        if any(p in norm_text for p in ("đồng phân tích", "phân tích toàn cảnh", "tìm điểm ẩn", "chi tiết ẩn")):
            return SniffResult(
                is_intercepted=True,
                intent="CO_ANALYZE",
                action_type="co_analyze",
                raw_query=text,
                cleaned_slot=text,
                confidence=0.92,
            )
        return None

    def _sniff_youtube(self, text: str, norm_text: str) -> Optional[SniffResult]:
        has_yt = any(k in norm_text for k in ("youtube", "ytb"))
        has_music = any(k in norm_text for k in ("nghe nhạc", "mở bài", "bật bài", "phát bài"))
        if not (has_yt or has_music):
            return None

        cleaned_slot = self.stripper.clean_youtube_slot(text)
        if not cleaned_slot or len(cleaned_slot) < 2:
            if any(p in norm_text for p in ("mở youtube đi", "mở youtube", "bật youtube")):
                return SniffResult(
                    is_intercepted=True,
                    intent="OS_YOUTUBE",
                    action_type="youtube_home",
                    raw_query=text,
                    cleaned_slot="https://www.youtube.com",
                    confidence=0.95,
                    metadata={"target": "youtube_home"},
                )
            return SniffResult(
                is_intercepted=True,
                intent="OS_YOUTUBE",
                action_type="youtube_search_clarify",
                raw_query=text,
                cleaned_slot="",
                confidence=0.9,
                needs_clarification=True,
                clarification_prompt="Bạn muốn mở bài hát hoặc video gì trên YouTube?",
                metadata={"target": "youtube", "status": "slot_empty"},
            )
        return SniffResult(
            is_intercepted=True,
            intent="OS_YOUTUBE",
            action_type="youtube_search",
            raw_query=text,
            cleaned_slot=cleaned_slot,
            confidence=0.95,
            metadata={"target": "youtube", "query": cleaned_slot},
        )

    def _sniff_volume_and_app(self, text: str, norm_text: str) -> Optional[SniffResult]:
        if any(k in norm_text for k in ("âm lượng", "volume", "tắt tiếng", "mute", "to lên", "nhỏ lại")):
            if any(k in norm_text for k in ("tắt tiếng", "mute", "im lặng")):
                return SniffResult(True, "OS_VOLUME", "tắt", text, 0.95, "volume_mute")
            if any(k in norm_text for k in ("tăng", "to lên", "bật to", "lớn hơn")):
                return SniffResult(True, "OS_VOLUME", "tăng", text, 0.95, "volume_up")
            if any(k in norm_text for k in ("giảm", "nhỏ lại", "nhỏ đi", "bé lại")):
                return SniffResult(True, "OS_VOLUME", "giảm", text, 0.95, "volume_down")
            match_num = re.search(r"\b(\d{1,3})\s*(%|phần trăm)?\b", norm_text)
            if match_num:
                val = int(match_num.group(1))
                if 0 <= val <= 100:
                    return SniffResult(True, "OS_VOLUME", str(val), text, 0.98, "volume_set", {"level": val})

        app_triggers = (
            "mở ứng dụng", "khởi động phần mềm", "khởi động ứng dụng",
            "bật phần mềm", "mở app", "bật app", "mở vscode", "mở vs code",
            "mở chrome", "mở notepad",
        )
        if any(k in norm_text for k in app_triggers) or re.search(
            r"^(?:bạn hãy|hãy|bạn)?\s*mở\s+(vs code|vscode|chrome|notepad)", norm_text
        ):
            cleaned_app = self.stripper.clean_app_slot(text)
            if cleaned_app:
                return SniffResult(
                    True, "OS_APP", cleaned_app, text, 0.95, "open_app", {"app": cleaned_app}
                )
        return None

    def sniff(self, text: str) -> SniffResult:
        """Phân loại tất định <1ms cho lệnh hệ thống và các đường dẫn chuyên biệt."""
        if not text or not text.strip():
            return SniffResult(is_intercepted=False, raw_query=text)
        norm_text = text.lower().strip()
        for probe in (
            self._sniff_quick_commands,
            self._sniff_research_and_memory,
            self._sniff_youtube,
            self._sniff_volume_and_app,
        ):
            res = probe(text, norm_text)
            if res is not None:
                return res
        return SniffResult(is_intercepted=False, raw_query=text, confidence=0.0)
