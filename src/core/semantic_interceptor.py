"""
semantic_interceptor.py — Bộ Giáp Ngữ Nghĩa & Fast Router (Layered Clean Architecture).
Tách rõ intercept_fast() (<1ms, 0 HTTP) cho Main Thread và intercept_semantic() cho Worker Thread,
kèm bộ đệm 1-lượt cho vector truy vấn để HybridRAG không nhúng lặp lại 2 lần.
"""
import json
import logging
import math
import os
import re
import threading
from typing import Any, Callable, List, Optional, Tuple

import numpy as np

from src.core.intent_sniffer import HybridIntentSniffer, SniffResult
from src.core.interfaces import IMemoryStore
from src.services.daily import media_service, os_service, workspace_service

logger = logging.getLogger("SemanticInterceptor")

THRESHOLD = 0.70
_ANCHORS_MAP: dict[str, list[str]] = {}


def cosine_similarity(v1: List[float], v2: List[float]) -> float:
    """Tính cosine similarity giữa 2 vector."""
    dot_product = sum(a * b for a, b in zip(v1, v2))
    norm_a = math.sqrt(sum(a * a for a in v1))
    norm_b = math.sqrt(sum(b * b for b in v2))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot_product / (norm_a * norm_b)


class SemanticInterceptor:
    """Phân luồng nhanh ở đầu pipeline kèm cache embedding 1-lượt."""

    def __init__(
        self,
        embed_func: Callable[[str], List[float]],
        memory_store: Optional[IMemoryStore] = None,
    ) -> None:
        self.embed_func = embed_func
        self._memory_store = memory_store
        self.sniffer = HybridIntentSniffer()
        self._anchor_vectors: List[Tuple[str, List[float]]] = []
        self._is_ready = False
        self._status = "INITIALIZING"
        self._query_cache: Optional[Tuple[str, List[float]]] = None
        self._cache_lock = threading.Lock()

        global _ANCHORS_MAP
        config_path = os.path.join(os.path.dirname(__file__), "intents.json")
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                _ANCHORS_MAP = json.load(f)
        except Exception as e:
            logger.error("[SemanticInterceptor] Lỗi nạp intents.json: %s", e)
            _ANCHORS_MAP = {}

        logger.info("[SemanticInterceptor] Đang mã hóa tập Anchors...")
        threading.Thread(target=self._init_anchors, daemon=True).start()

    def _init_anchors(self) -> None:
        try:
            for intent, phrases in _ANCHORS_MAP.items():
                for phrase in phrases:
                    vec = self.embed_func(phrase)
                    self._anchor_vectors.append((intent, vec))
            self._anchor_matrix = np.array([v for _, v in self._anchor_vectors])
            norms = np.linalg.norm(self._anchor_matrix, axis=1, keepdims=True)
            self._anchor_matrix = np.divide(
                self._anchor_matrix,
                norms,
                out=np.zeros_like(self._anchor_matrix),
                where=norms != 0,
            )
            self._is_ready = True
            self._status = "READY"
            logger.info("[SemanticInterceptor] Đã mã hóa xong %d neo ngữ nghĩa.", len(self._anchor_vectors))
        except Exception as e:
            logger.error("[SemanticInterceptor] Lỗi khởi tạo anchors: %s", e)
            self._is_ready = False
            self._status = "DEGRADED"

    @staticmethod
    def _norm_cache_key(text: str) -> str:
        return re.sub(r"\s+", " ", (text or "").strip().lower())

    def embed_cached(self, text: str) -> List[float]:
        """Tính hoặc tái sử dụng vector nhúng cho cùng 1 câu truy vấn."""
        key = self._norm_cache_key(text)
        with self._cache_lock:
            if self._query_cache and self._query_cache[0] == key:
                return list(self._query_cache[1])
        vec = list(self.embed_func(text))
        with self._cache_lock:
            self._query_cache = (key, vec)
        return vec

    def get_cached_vector(self, text: str) -> Optional[List[float]]:
        """Trả về vector đã nhúng nếu khớp câu truy vấn vừa rồi (0 gọi mạng)."""
        key = self._norm_cache_key(text)
        with self._cache_lock:
            if self._query_cache and self._query_cache[0] == key:
                return list(self._query_cache[1])
        return None

    def _filter_whisper_hallucination(self, text: str) -> bool:
        hallucinations = (
            "cảm ơn các bạn", "xin chào các bạn", "subtitles by", "amara.org",
            "thanks for watching", "hẹn gặp lại", "chúc một ngày tốt lành", "nhớ đăng ký kênh",
        )
        lower_text = text.lower().strip()
        if len(text.split()) < 10 and any(h in lower_text for h in hallucinations):
            logger.info("[SemanticInterceptor] Chặn Whisper Hallucination (Blacklist): %s", text[:50])
            return True
        words = lower_text.split()
        for i in range(len(words) - 2):
            if words[i] == words[i + 1] == words[i + 2]:
                logger.info("[SemanticInterceptor] Chặn Whisper Hallucination (Repetition): %s", text[:50])
                return True
        return False

    def _dispatch_sniff_result(
        self, sniff_res: SniffResult, text: str, last_response: str
    ) -> Tuple[Optional[Any], Optional[str]]:
        if sniff_res.needs_clarification:
            return sniff_res.clarification_prompt, "fast"
        intent = sniff_res.intent
        if intent == "TIME_QUERY":
            return os_service.get_current_time(), "fast"
        if intent == "NINJA_COPY":
            if not last_response:
                return "Chưa có câu trả lời nào để copy.", "fast"
            try:
                import pyperclip

                pyperclip.copy(last_response)
                return "Đã sao chép câu trả lời vào bộ nhớ tạm.", "fast"
            except ImportError:
                return "Lỗi: Chưa cài thư viện pyperclip.", "fast"
        if intent == "FORCE_WEB":
            return {"intent": "daily_task", "query": sniff_res.cleaned_slot, "force_web": True}, "router"
        if intent == "EXPORT_DOCX":
            return {"intent": "EXPORT_DOCX", "topic": sniff_res.cleaned_slot, "query": text}, "router"
        if intent in ("MEMORY_CRUD", "CO_ANALYZE", "COMPARE_PAPERS"):
            return {"intent": intent.lower(), "query": text}, "router"
        if intent == "OS_YOUTUBE":
            if sniff_res.action_type == "youtube_home":
                return media_service.open_youtube_home(), "ninja"
            return media_service.search_youtube(sniff_res.cleaned_slot), "ninja"
        if intent == "OS_VOLUME":
            return os_service.system_volume(sniff_res.cleaned_slot), "ninja"
        if intent == "OS_APP":
            return os_service.open_application(sniff_res.cleaned_slot), "ninja"
        return None, None

    def intercept_fast(
        self, user_input: str, last_response: str = "", request_origin: str = "user_text"
    ) -> Tuple[Optional[Any], Optional[str]]:
        """Nhánh tốc độ <1ms, không gọi HTTP embedding — an toàn chạy trên Main Thread."""
        text = user_input.strip()
        if not text:
            return None, "ignore_empty"
        if self._filter_whisper_hallucination(text):
            return None, "ignore_hallucination"
        sniff_res = self.sniffer.sniff(text)
        if sniff_res.is_intercepted:
            res, mode = self._dispatch_sniff_result(sniff_res, text, last_response)
            if isinstance(res, dict):
                res.setdefault("request_origin", request_origin)
            return res, mode
        return None, None

    def intercept_semantic(
        self, user_input: str, last_response: str = "", request_origin: str = "user_text"
    ) -> Tuple[Optional[Any], Optional[str]]:
        """Nhánh đối sánh ngữ nghĩa bằng embedding cache — chạy trong Worker Thread."""
        text = user_input.strip()
        if not text:
            return None, None
        if not self._is_ready:
            if self._status == "DEGRADED":
                logger.warning("[SemanticInterceptor] Fallback mode. Embeddings unavailable.")
            return {"intent": "research_query", "query": text, "request_origin": request_origin}, "router"

        raw_vec = self.embed_cached(text)
        user_vec = np.array(raw_vec)
        user_norm = np.linalg.norm(user_vec)
        if user_norm > 0:
            user_vec = user_vec / user_norm

        if hasattr(self, "_anchor_matrix"):
            scores = self._anchor_matrix @ user_vec
            best_idx = int(np.argmax(scores))
            best_score = float(scores[best_idx])
            best_intent = self._anchor_vectors[best_idx][0]
        else:
            best_intent = None
            best_score = -1.0

        logger.info("[Semantic Tuning] '%s' -> %s | %.4f", text[:50], best_intent, best_score)
        if best_score < THRESHOLD or best_intent is None:
            return {
                "intent": "research_query",
                "query": text,
                "query_vector": raw_vec,
                "request_origin": request_origin,
            }, "router"
        res, mode = self._execute_intent(best_intent, text, last_response, request_origin=request_origin)
        if mode == "router" and isinstance(res, dict):
            res.setdefault("query_vector", raw_vec)
            res.setdefault("request_origin", request_origin)
        return res, mode

    def intercept(
        self, user_input: str, last_response: str = "", request_origin: str = "user_text"
    ) -> Tuple[Optional[Any], Optional[str]]:
        """Điểm vào tổng hợp tương thích ngược (fast -> semantic)."""
        fast_res, fast_mode = self.intercept_fast(user_input, last_response, request_origin=request_origin)
        if fast_mode in ("ignore_empty", "ignore_hallucination"):
            return None, None
        if fast_mode is not None:
            return fast_res, fast_mode
        return self.intercept_semantic(user_input, last_response, request_origin=request_origin)

    def _extract_payload(self, text: str, start_words: List[str]) -> str:
        lower_text = text.lower().strip()
        pattern = (
            r"^(?:bạn hãy|hãy|bạn|làm ơn)?\s*(?:"
            + "|".join(start_words)
            + r")\s*(?:rằng|là|nội dung|:)?\s*(.*)"
        )
        match = re.search(pattern, lower_text, re.IGNORECASE)
        if match and match.group(1).strip():
            return match.group(1).strip()
        return text.strip()

    def _sanitize_command(self, cmd: str) -> str:
        return re.sub(r"[^a-zA-Z0-9\s-]", "", cmd).strip()

    def _handle_obsidian_save(self, text: str, last_response: str) -> Tuple[Any, str]:
        if any(k in text.lower() for k in ("bạn vừa nói", "thông tin vừa rồi", "câu vừa rồi")):
            payload = last_response or "Không có câu trả lời nào trước đó để lưu."
        else:
            payload = self._extract_payload(
                text,
                ["lưu vào ghi chú", "nhớ nội dung này", "ghi vào sổ tay", "lưu thông tin", "ghi nhớ", "lưu", "nhớ"],
            ) or text
        if self._memory_store:
            try:
                self._memory_store.save_quick_note(payload)
                return f"Đã ghi nhớ: {payload[:80]}", "ninja"
            except Exception as e:
                logger.error("[Interceptor] Lỗi lưu ghi chú SQLite: %s", e)
                return f"Lỗi lưu ghi chú: {e}", "ninja"
        return "Hệ thống chưa sẵn sàng lưu ghi chú.", "ninja"

    def _handle_ninja_utilities(self, intent: str, last_response: str) -> Tuple[Any, str]:
        if intent == "NINJA_COPY":
            if not last_response:
                return "Chưa có câu trả lời nào để copy.", "fast"
            try:
                import pyperclip

                pyperclip.copy(last_response)
                return "Đã sao chép câu trả lời vào bộ nhớ tạm.", "fast"
            except ImportError:
                return "Lỗi: Chưa cài thư viện pyperclip.", "fast"
        if intent == "NINJA_TOAST":
            if last_response:
                try:
                    from win11toast import toast

                    toast("Digital Scholar", last_response[:200], duration="long")
                except Exception as e:
                    logger.warning("[Interceptor] Lỗi toast: %s", e)
            return "Đã hiển thị thông báo góc màn hình.", "fast"
        return "REPEAT_LAST_VOICE", "ninja"

    def _execute_intent(
        self, intent: str, text: str, last_response: str, request_origin: str = "user_text"
    ) -> Tuple[Optional[Any], Optional[str]]:
        if intent == "GREETING":
            return "Chào sếp! Hệ thống luôn sẵn sàng hỗ trợ, sếp cần giúp gì ạ?", "fast"
        if intent == "TIME_QUERY":
            return os_service.get_current_time(), "fast"
        if intent == "OS_VOLUME":
            return os_service.system_volume(
                self._extract_payload(text, ["tăng", "giảm", "tắt", "mở", "điều chỉnh"]) or text
            ), "ninja"
        if intent == "OS_YOUTUBE":
            return media_service.search_youtube(
                self._extract_payload(text, ["mở", "bật", "tìm", "phát", "youtube", "bài hát", "video"]) or text
            ), "ninja"
        if intent == "OS_WEBSITE":
            return os_service.open_website(
                self._extract_payload(text, ["mở trang web", "vào trang", "truy cập", "mở", "vào"]) or text
            ), "ninja"
        if intent == "OS_APP":
            return os_service.open_application(
                self._extract_payload(text, ["mở app", "bật app", "mở", "bật", "khởi động"]) or text
            ), "ninja"
        if intent == "CALENDAR_VIEW":
            return workspace_service.get_calendar_events(text), "fast"
        if intent == "CALENDAR_CREATE":
            return (
                workspace_service.create_calendar_event(
                    text, memory_store=self._memory_store, request_origin=request_origin
                ),
                "fast",
            )
        if intent == "OBSIDIAN_SAVE":
            return self._handle_obsidian_save(text, last_response)
        if intent == "FORCE_WEB":
            payload = self._extract_payload(text, ["hãy", "tìm trên mạng", "tra google", "bỏ qua rag"]) or text
            return {"intent": "daily_task", "query": payload, "force_web": True}, "router"
        if intent == "SMALL_TALK":
            return {"intent": "daily_task", "query": text}, "router"
        if intent == "EXPORT_DOCX":
            topic = self._extract_payload(text, ["xuất", "báo cáo", "word", "docx", "tạo file"]) or "Báo cáo chung"
            return {"intent": "EXPORT_DOCX", "topic": topic, "query": text}, "router"
        if intent in ("NINJA_COPY", "NINJA_TOAST", "NINJA_REPEAT"):
            return self._handle_ninja_utilities(intent, last_response)
        return None, None
