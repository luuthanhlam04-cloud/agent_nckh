# -*- coding: utf-8 -*-
import os
import re
import json
import time
import logging
import asyncio
import inspect
import tempfile
from typing import Any, Callable, Dict, List, Optional
from PyQt6.QtCore import QThread, pyqtSignal, QTimer, QUrl

import keyboard

from src.core.coordinator import RequestCoordinator
from src.shared.config import TTS_VOICE, TTS_RATE, TTS_PITCH

logger = logging.getLogger("Workers")

GLOBAL_HOTKEY = "ctrl+space"
VOICE_HOTKEY = "alt+v"
TTS_MAX_CHARS = 800

try:
    import edge_tts as _edge_tts_mod
    _EDGE_TTS_AVAILABLE = True
except ImportError:
    _EDGE_TTS_AVAILABLE = False



class AIWorker(QThread):
    """
    Chay toan bo pipeline AI trong Worker Thread.
    Giao tiep voi Main Thread ONLY qua pyqtSignal.
    KHONG duoc dong vao bat ky widget Qt nao trong run().
    """
    sig_chunk = pyqtSignal(str)      # Delta text de danh may hien thi tren UI
    sig_sentence = pyqtSignal(str)   # Cau hoan chinh de day vao TTSWorker
    sig_finished = pyqtSignal(str)   # Phat ket qua tong ve Main Thread
    sig_engine   = pyqtSignal(str)   # Phat loai engine: rag, socratic, web, desktop, direct
    sig_error    = pyqtSignal(str)   # Phat thong bao loi

    def __init__(
        self,
        user_input: Any,
        process_fn: Callable,
        semantic_fn: Optional[Callable[[str, str], Any]] = None,
        last_response: str = "",
        request_origin: str = "user_text",
        parent: Any = None,
    ) -> None:
        super().__init__(parent)
        self._user_input = user_input
        self._process_fn = process_fn
        self._semantic_fn = semantic_fn
        self._last_response = last_response
        self._request_origin = request_origin

    def _prepare_payload(self) -> tuple[Any, Optional[str]]:
        """Chạy semantic embedding routing trên Worker Thread (0 chặn Main Thread)."""
        if self._semantic_fn is None or not isinstance(self._user_input, str):
            payload = self._user_input
            if isinstance(payload, dict):
                payload.setdefault("request_origin", self._request_origin)
                return payload, None
            return {"intent": "research_query", "query": str(payload), "request_origin": self._request_origin}, None
        kwargs: Dict[str, Any] = {"last_response": self._last_response}
        if "request_origin" in inspect.signature(self._semantic_fn).parameters:
            kwargs["request_origin"] = self._request_origin
        result, mode = self._semantic_fn(self._user_input, **kwargs)
        if mode in ("fast", "ninja") and isinstance(result, str) and result:
            return result, mode
        if isinstance(result, dict):
            result.setdefault("request_origin", self._request_origin)
            return result, None
        if result is not None:
            return result, None
        return {"intent": "research_query", "query": self._user_input, "request_origin": self._request_origin}, None

    def _detect_engine_label(self, resolved_input: Any, full_text: str) -> str:
        if isinstance(resolved_input, dict):
            intent = resolved_input.get("intent", "")
            if intent == "daily_task":
                return "desktop"
            if intent == "research_journal":
                return "socratic"
            if intent in ("research_query", "co_analyze", "compare_papers"):
                return "rag"
        if any(k in full_text for k in ("Nguồn:", "Tài liệu:", "GraphRAG", "[Chunk", "Evidence")):
            return "rag"
        if any(k in full_text for k in ("Nhật ký", "Socratic", "Đồng phân tích", "Ghi chép nghiên cứu")):
            return "socratic"
        if any(k in full_text for k in ("DuckDuckGo", "Tìm kiếm:", "ddgs")):
            return "web"
        return "direct"

    def run(self) -> None:
        """Chạy trong Worker Thread. Không đụng vào widget Qt nào ở đây."""
        try:
            resolved_input, direct_mode = self._prepare_payload()
            if direct_mode in ("fast", "ninja") and isinstance(resolved_input, str):
                self._emit_direct_response(resolved_input)
                return

            gen = self._process_fn(resolved_input)
            full_text = self._stream_generator_output(gen)
            engine = self._detect_engine_label(resolved_input, full_text)
            self._safe_emit(self.sig_engine, engine)
            self._safe_emit(self.sig_finished, full_text)
        except Exception as e:
            logger.error("[AIWorker] Loi: %s", e, exc_info=True)
            self._safe_emit(self.sig_error, f"He thong gap su co: {str(e)[:120]}")

    def _stream_generator_output(self, gen: Any) -> str:
        full_text = ""
        sentence_buffer = ""
        for chunk in gen:
            if not self.isRunning():
                break
            if not chunk:
                continue
            full_text += chunk
            sentence_buffer += chunk
            self._safe_emit(self.sig_chunk, chunk)
            if re.search(r"[.?!](?:\s+|\n+|$)", sentence_buffer) and len(sentence_buffer.strip()) > 10:
                self._safe_emit(self.sig_sentence, sentence_buffer.strip())
                sentence_buffer = ""
        if sentence_buffer.strip():
            self._safe_emit(self.sig_sentence, sentence_buffer.strip())
        return full_text

    def _emit_direct_response(self, text: str) -> None:
        self._safe_emit(self.sig_chunk, text)
        self._safe_emit(self.sig_sentence, text)
        self._safe_emit(self.sig_engine, "desktop")
        self._safe_emit(self.sig_finished, text)

    @staticmethod
    def _safe_emit(sig: Any, value: Any) -> None:
        try:
            sig.emit(value)
        except RuntimeError:
            pass


# ==============================================================================
#  TTSWorker - Worker Thread phat giong noi
# ==============================================================================

def _synthesize_tts_chunk(
    chunk_text: str,
    tts_provider: Any = None,
) -> Optional[str]:
    """Làm sạch LaTeX/Markdown và tổng hợp audio qua ITTSProvider."""
    from src.utils.tts_sanitizer import sanitize_for_tts

    text_for_tts = sanitize_for_tts(chunk_text)
    if not text_for_tts:
        return None
    if tts_provider is not None:
        return tts_provider.synthesize(text_for_tts)
    if not _EDGE_TTS_AVAILABLE:
        return None
    fd, path = tempfile.mkstemp(suffix=".mp3")
    os.close(fd)
    loop = asyncio.new_event_loop()
    try:
        kwargs = {"voice": TTS_VOICE}
        if TTS_RATE and TTS_RATE != "+0%":
            kwargs["rate"] = TTS_RATE
        if TTS_PITCH and TTS_PITCH != "+0Hz":
            kwargs["pitch"] = TTS_PITCH
        try:
            loop.run_until_complete(_edge_tts_mod.Communicate(text_for_tts, **kwargs).save(path))
        except Exception:
            loop.run_until_complete(_edge_tts_mod.Communicate(text_for_tts, voice=TTS_VOICE).save(path))
        return path if os.path.exists(path) and os.path.getsize(path) > 0 else None
    except Exception as ex:
        logger.warning("[TTSWorker] Loi tong hop am thanh: %s", ex)
        return None
    finally:
        loop.close()


class TTSWorker(QThread):
    """
    Tổng hợp giọng nói qua ITTSProvider (EdgeTTSProvider / VieNeuONNXTTSProvider) trong Worker Thread.
    """
    sig_chunk_ready = pyqtSignal(str)
    sig_done = pyqtSignal()

    def __init__(self, parent: Any = None, tts_provider: Any = None) -> None:
        super().__init__(parent)
        import queue
        self.queue: queue.Queue[Optional[str]] = queue.Queue()
        self._is_running = True
        self._provider = tts_provider
        self._first_sentence = True

    def add_sentence(self, sentence: str) -> None:
        """Thêm câu vào hàng đợi; tách mệnh đề đầu để cất tiếng sớm."""
        from src.utils.tts_sanitizer import split_first_clause

        if self._first_sentence:
            self._first_sentence = False
            for part in split_first_clause(sentence):
                self.queue.put(part)
            return
        self.queue.put(sentence)

    def stop(self) -> None:
        """Gửi tín hiệu dừng sau khi phát hết hàng đợi."""
        self._is_running = False
        self.queue.put(None)

    def run(self) -> None:
        if self._provider is None and not _EDGE_TTS_AVAILABLE:
            logger.warning("[TTSWorker] Chưa có ITTSProvider khả dụng. Bỏ qua TTS.")
            try:
                self.sig_done.emit()
            except RuntimeError:
                pass
            return

        import queue
        try:
            while True:
                try:
                    sentence = self.queue.get(timeout=0.5)
                except queue.Empty:
                    if not self._is_running:
                        break
                    continue
                if sentence is None:
                    break
                path = _synthesize_tts_chunk(sentence, tts_provider=self._provider)
                if path:
                    try:
                        self.sig_chunk_ready.emit(path)
                    except RuntimeError:
                        break
            try:
                self.sig_done.emit()
            except RuntimeError:
                pass
        except Exception as e:
            logger.error("[TTSWorker] Loi tai TTS: %s", e, exc_info=True)
            try:
                self.sig_done.emit()
            except RuntimeError:
                pass


# ==============================================================================
#  VoiceWorker - Worker Thread xu ly STT (Gemini Cloud API)
# ==============================================================================

class VoiceWorker(QThread):
    """
    Worker thuc hien STT bang Gemini Live API (Sprint 1+2).
    - Sprint 1: Singleton Client, Timeout, Selective Retry, Metrics.
    - Sprint 2: CancelToken -> ESC huy request giua chung.
    - Sprint 3 (coming): nhan live_stt da stream san tu ben ngoai.
    """
    sig_finished = pyqtSignal(str)   # text tra ve Main Thread

    def __init__(self, audio_bytes: bytes, parent=None,
                 live_stt=None):  # Sprint 3: live_stt co the inject tu ben ngoai
        super().__init__(parent)
        self._audio_bytes = audio_bytes
        self._live_stt    = live_stt   # None = tu tao, khong None = streaming mode
        from src.ui.voice_engine import CancelToken
        self._cancel_token = CancelToken()

    def cancel(self) -> None:
        """
        Huy STT request dang chay. An toan khi goi tu Main Thread.
        GeminiLiveSTT.get_transcript() se kiem tra token va dung ngay.
        """
        logger.info("[VoiceWorker] cancel() duoc goi.")
        self._cancel_token.cancel()

    def run(self) -> None:
        try:
            from src.ui.voice_engine import GeminiLiveSTT, GeminiSTT
            from src.ui.voice_errors import VoiceCancelledError
            import time

            t0 = time.perf_counter()

            # Lay live_stt inject tu ben ngoai (Sprint 3) hoac tu tao (Sprint 1/2)
            live_stt = self._live_stt or GeminiLiveSTT()
            if not self._live_stt:
                # Batch mode: push toan bo audio roi moi gui
                live_stt.start()
                live_stt.push(self._audio_bytes)
                live_stt.stop()

            # Tra transcript (co timeout + selective retry + cancel_token)
            text = live_stt.get_transcript(cancel_token=self._cancel_token)

            # Fallback sang GeminiSTT batch neu Live tra ve rong
            if not text and not self._cancel_token.is_cancelled():
                logger.warning("[VoiceWorker] Live STT tra ve rong, fallback GeminiSTT batch...")
                text = GeminiSTT().transcribe(self._audio_bytes)

            total_ms = (time.perf_counter() - t0) * 1000
            logger.info("[Metrics] VoiceWorker total: %.0fms", total_ms)

            try:
                self.sig_finished.emit(text if text else "Lỗi: STT trả về kết quả trống.")
            except RuntimeError:
                pass

        except Exception as e:
            from src.ui.voice_errors import VoiceCancelledError
            if isinstance(e, VoiceCancelledError):
                logger.info("[VoiceWorker] Request bi huy boi user.")
                try:
                    self.sig_finished.emit("")   # emit rong -> spotlight biet bi huy, khong show loi
                except RuntimeError:
                    pass
            else:
                logger.error("[VoiceWorker] Loi: %s", e, exc_info=True)
                try:
                    self.sig_finished.emit(f"Lỗi giải mã: {str(e)[:80]}")
                except RuntimeError:
                    pass



# ==============================================================================
#  GlobalHotkeyWorker - Lang nghe phim tat toan cuc
# ==============================================================================

class GlobalHotkeyWorker(QThread):
    """
    Lang nghe phim tat Ctrl+Space toan cuc trong Worker Thread rieng.
    keyboard.wait() la ham blocking -> PHAI chay trong thread rieng.

    Yeu cau: Chay Python voi quyen Administrator tren Windows.
    Neu khong co quyen -> log warning, khong crash.

    [BUG-11 FIX] Them flag _running va phuong thuc stop() de dung sach.
    keyboard.unhook_all() giai phong hook truoc khi thread ket thuc.
    """
    sig_toggle = pyqtSignal()    # Phat ve Main Thread khi hotkey duoc bam
    sig_voice = pyqtSignal()     # Phat ve khi bam Alt+Space (Voice Mode - VAD toggle)
    sig_ptt_start = pyqtSignal() # [S2-PTT] Phat khi bat dau giu phim (PTT Mode)
    sig_ptt_stop  = pyqtSignal() # [S2-PTT] Phat khi tha phim (PTT Mode)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._running = True
        # Set daemon to True to prevent zombie process if app crashes
        self.setTerminationEnabled(True)

    def stop_listening(self):
        """Dung sach hotkey hook. Goi tu Main Thread truoc khi app thoat."""
        self._running = False
        try:
            import keyboard
            keyboard.unhook_all()   # Giai phong tat ca hook -> keyboard.wait() se return
            logger.info("[Hotkey] Da giai phong keyboard hooks.")
        except Exception as e:
            logger.debug("[Hotkey] Loi unhook keyboard: %s", e)

    def run(self):
        try:
            import keyboard

            def _on_hotkey():
                logger.info("[Hotkey] %s bam -> toggle_signal.", GLOBAL_HOTKEY)
                try:
                    self.sig_toggle.emit()
                except RuntimeError:
                    pass

            from src.shared.config import VOICE_MODE
            voice_mode = VOICE_MODE.strip().lower()
            logger.info("[Hotkey] Voice Mode: %s", voice_mode.upper())

            # trigger_on_release tranh key-repeat gay double-toggle tren Windows
            keyboard.add_hotkey(GLOBAL_HOTKEY, _on_hotkey, trigger_on_release=True)

            if voice_mode == "ptt":
                # Push-to-Talk: ho tro ca Alt+V va Alt+Space
                _ptt_active = False

                def _on_key_press(event):
                    nonlocal _ptt_active
                    if event.name in ('v', 'space') and keyboard.is_pressed('alt'):
                        if not _ptt_active:
                            _ptt_active = True
                            logger.info("[Hotkey] [PTT] Giu Alt+%s -> ptt_start.", event.name.upper())
                            try:
                                self.sig_ptt_start.emit()
                            except RuntimeError:
                                pass

                def _on_key_release(event):
                    nonlocal _ptt_active
                    if event.name in ('v', 'space', 'alt') and _ptt_active:
                        _ptt_active = False
                        logger.info("[Hotkey] [PTT] Tha phim -> ptt_stop.")
                        try:
                            self.sig_ptt_stop.emit()
                        except RuntimeError:
                            pass

                keyboard.on_press(_on_key_press)
                keyboard.on_release(_on_key_release)
                logger.info("[Hotkey] Dang lang nghe Alt+V / Alt+Space (PTT) va %s.", GLOBAL_HOTKEY)
            else:
                # VAD mode (toggle): ho tro Alt+V, Alt+Space va Ctrl+Shift+Space
                def _on_voice_hotkey():
                    logger.info("[Hotkey] Voice Hotkey bam -> voice_signal.")
                    try:
                        self.sig_voice.emit()
                    except RuntimeError:
                        pass

                keyboard.add_hotkey("alt+v", _on_voice_hotkey)
                keyboard.add_hotkey("alt+space", _on_voice_hotkey)
                keyboard.add_hotkey("ctrl+shift+space", _on_voice_hotkey)
                logger.info("[Hotkey] Dang lang nghe Alt+V / Alt+Space va %s (VAD mode).", GLOBAL_HOTKEY)

            keyboard.wait()  # Blocking: giu thread song - se return khi unhook_all() duoc goi

        except ImportError:
            logger.warning("[Hotkey] Thu vien 'keyboard' chua cai. Hotkey bi tat.")
        except Exception as e:
            logger.error("[Hotkey] Loi: %s. Hotkey bi tat.", e, exc_info=True)
