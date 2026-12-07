"""
spotlight.py - Cửa sổ Spotlight UI PyQt6 (Facade + UI Composition).
Ủy quyền luồng phát TTS sang TTSController và thu âm/STT sang VoiceController.
Giữ nguyên public exports (SpotlightWindow, GlobalHotkeyWorker) và các signals.
"""
import logging
import os
import threading
import time
from typing import Any, Callable, Optional

from PyQt6.QtCore import (
    QEasingCurve,
    QPropertyAnimation,
    QRect,
    QRectF,
    Qt,
    QTimer,
    QUrl,
    pyqtSignal,
)
from PyQt6.QtGui import QCursor, QLinearGradient, QPainter, QPainterPath
from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer
from PyQt6.QtWidgets import QApplication, QWidget

from src.ui.styles import (
    ANIMATION_DURATION, BORDER_RADIUS, COLOR_BG_BOT, COLOR_BG_TOP,
    PARTICLES_ENABLED, PLACEHOLDER_TEXT, THEME_MODE,
    WINDOW_HEIGHT_MAX, WINDOW_HEIGHT_MIN, WINDOW_WIDTH,
)
from src.ui.tts_controller import TTSController
from src.ui.voice_controller import VoiceController
from src.ui.widgets import build_spotlight_layout, paint_filigree_frame
from src.ui.workers import AIWorker, GlobalHotkeyWorker, TTSWorker, VoiceWorker

logger = logging.getLogger("SpotlightUI")

__all__ = [
    "SpotlightWindow",
    "GlobalHotkeyWorker",
    "AIWorker",
    "TTSWorker",
    "VoiceWorker",
]


def _resolve_greeting_path() -> Optional[str]:
    gname = "greeting_wibu.mp3" if THEME_MODE == "wibu" else "greeting.mp3"
    root = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
    gpath = os.path.join(root, "assets", gname)
    if not os.path.exists(gpath) or os.path.getsize(gpath) == 0:
        gpath = os.path.join(root, "assets", "greeting.mp3")
    if os.path.exists(gpath) and os.path.getsize(gpath) > 0:
        return gpath
    return None


class SpotlightWindow(QWidget):
    """Cửa sổ Spotlight nổi, nhẹ, ủy quyền Voice & TTS cho controller riêng."""

    sig_vad_stopped = pyqtSignal()
    sig_audio_level = pyqtSignal(float)

    def __init__(
        self,
        process_fn: Optional[Callable] = None,
        intercept_fn: Optional[Callable] = None,
        intercept_semantic_fn: Optional[Callable] = None,
        tts_provider: Any = None,
        particles_enabled: Optional[bool] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._process_fn = process_fn
        self._intercept_fn = intercept_fn
        self._intercept_semantic_fn = intercept_semantic_fn
        self._particles_enabled = PARTICLES_ENABLED if particles_enabled is None else particles_enabled
        self._last_response = ""
        self._pending_origin: str = "user_text"
        self._ai_worker: Optional[AIWorker] = None
        self._greeting_player: Optional[QMediaPlayer] = None
        self._greeting_audio: Optional[QAudioOutput] = None

        self._tts_ctrl = TTSController(parent=self, tts_provider=tts_provider)
        self._voice_ctrl = VoiceController(parent=self)

        self._connect_controller_signals()
        self._setup_window()
        self._setup_ui()
        self._setup_animation()
        self._setup_greeting_player()
        self._setup_tts_player()

        threading.Thread(
            target=self._prewarm_voice_client, daemon=True, name="PrewarmGeminiClient"
        ).start()

    def _connect_controller_signals(self) -> None:
        self._voice_ctrl.sig_vad_stopped.connect(self.sig_vad_stopped.emit)
        self._voice_ctrl.sig_audio_level.connect(self.sig_audio_level.emit)
        self._voice_ctrl.sig_recording_started.connect(self._on_voice_recording_started)
        self._voice_ctrl.sig_transcribing_started.connect(self._on_voice_transcribing_started)
        self._voice_ctrl.sig_transcript_ready.connect(self._on_voice_finished)
        self._voice_ctrl.sig_audio_empty.connect(self._on_voice_audio_empty)
        self._tts_ctrl.sig_playback_started.connect(self._on_tts_playback_started)
        self._tts_ctrl.sig_playback_finished.connect(self._on_tts_playback_finished)
        self.sig_vad_stopped.connect(self._on_vad_stop)
        self.sig_audio_level.connect(self._on_audio_level_received)

    def _on_tts_playback_started(self) -> None:
        self.portrait.set_state("speaking")
        self.header.set_status("speaking")

    def _on_tts_playback_finished(self) -> None:
        self.portrait.set_state("idle")
        self.header.set_status("ready")

    @staticmethod
    def _prewarm_voice_client() -> None:
        """Warm Singleton Client ngay khi app khởi động (daemon thread)."""
        try:
            from src.ui.voice_engine import prewarm_client

            prewarm_client()
        except Exception as e:
            logging.getLogger("VoiceEngine").warning("[prewarm] Khong warm duoc: %s", e)

    def _setup_window(self) -> None:
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedWidth(WINDOW_WIDTH)
        self.setMinimumHeight(WINDOW_HEIGHT_MIN)
        self.setMaximumHeight(WINDOW_HEIGHT_MAX)
        self.resize(WINDOW_WIDTH, WINDOW_HEIGHT_MIN)
        screen = QApplication.primaryScreen().geometry()
        self.move((screen.width() - WINDOW_WIDTH) // 2, int(screen.height() * 0.28))

    def _setup_ui(self) -> None:
        build_spotlight_layout(self, particles_enabled=self._particles_enabled)

    def _setup_animation(self) -> None:
        self._anim = QPropertyAnimation(self, b"geometry")
        self._anim.setDuration(ANIMATION_DURATION)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def paintEvent(self, event: Any) -> None:
        """Vẽ nền nhung đêm Moonlit cùng viền vàng champagne kép & sao 4 cánh."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(1.0, 1.0, float(self.width() - 2), float(self.height() - 2))
        path = QPainterPath()
        path.addRoundedRect(rect, float(BORDER_RADIUS), float(BORDER_RADIUS))
        grad = QLinearGradient(0, 0, 0, float(self.height()))
        grad.setColorAt(0.0, COLOR_BG_TOP)
        grad.setColorAt(1.0, COLOR_BG_BOT)
        painter.fillPath(path, grad)
        paint_filigree_frame(painter, rect, radius=float(BORDER_RADIUS))
        painter.end()

    def resizeEvent(self, event: Any) -> None:
        if hasattr(self, "particles"):
            self.particles.setGeometry(self.rect())
        super().resizeEvent(event)

    def showEvent(self, event: Any) -> None:
        if hasattr(self, "particles"):
            self.particles.setGeometry(self.rect())
            self.particles.start_particles()
        super().showEvent(event)

    def hideEvent(self, event: Any) -> None:
        if hasattr(self, "particles"):
            self.particles.stop_particles()
        super().hideEvent(event)

    def _on_audio_level_received(self, lvl: float) -> None:
        if self._voice_ctrl.is_recording and hasattr(self, "visualizer"):
            self.visualizer.set_audio_level(lvl)

    def _toggle_tts_replay(self) -> None:
        if self._tts_ctrl.is_playing:
            self._tts_ctrl.stop_playback()
            self.header.set_status("ready")
        elif self._last_response:
            self._tts_ctrl.start_tts(self._last_response)
            self.header.set_status("speaking")

    def _copy_response(self) -> None:
        if self._last_response:
            clipboard = QApplication.clipboard()
            if clipboard:
                clipboard.setText(self._last_response)
                self.header.set_status("ready", "✔ ĐÃ SAO CHÉP")
                QTimer.singleShot(2000, lambda: self.header.set_status("ready"))

    def _on_submit(self) -> None:
        text = self.input_box.text().strip()
        if not text or self._is_busy():
            return
        origin = self._pending_origin
        self._pending_origin = "user_text"
        self.input_box.clear()

        if self._intercept_fn:
            try:
                result, mode = self._intercept_fn(text, last_response=self._last_response)
            except Exception as e:
                logger.error("[SpotlightWindow] Interceptor loi: %s", e, exc_info=True)
                result, mode = None, None

            if mode in ("ignore", "ignore_empty", "ignore_hallucination"):
                self.hide()
                return
            if result is not None and mode is not None:
                if isinstance(result, dict):
                    result.setdefault("request_origin", origin)
                self._handle_interceptor_result(result, mode, text, request_origin=origin)
                return

        self._start_ai_mode(text, request_origin=origin)

    def _handle_interceptor_result(
        self, result: Any, mode: str, original_text: str, request_origin: str = "user_text"
    ) -> None:
        if mode == "ninja":
            self.hide()
            if isinstance(result, str) and result and result != "REPEAT_LAST_VOICE":
                self._show_toast(result)
            elif result == "REPEAT_LAST_VOICE" and self._last_response:
                self._tts_ctrl.start_tts(self._last_response)
            return
        if mode == "router":
            if isinstance(result, dict):
                result.setdefault("request_origin", request_origin)
                intent_type = result.get("intent", "research_query")
                if intent_type == "daily_task":
                    self._show_result("Đang xử lý nhanh...")
                elif intent_type == "research_query":
                    self._show_result("Đang nghiên cứu chuyên sâu...")
            self._start_ai_mode(result, request_origin=request_origin)
            return
        if mode == "fast" and isinstance(result, str) and result:
            self._show_result(result)
            self._last_response = result
            self.engine_badge.set_engine("desktop")
            self.header.set_status("ready")
            self._tts_ctrl.start_tts(result)

    def _start_ai_mode(self, text: Any, request_origin: str = "user_text") -> None:
        if self._process_fn is None:
            self._show_result("[Core AI chua san sang]\nKiem tra API Keys trong file .env.")
            return
        if self._is_busy():
            return

        self.status_label.show()
        self.header.set_status("thinking")
        self.portrait.set_state("thinking")
        self.engine_badge.clear()
        self.result_box.hide()
        self.result_box.clear()
        self._expand_window()
        self.input_box.setEnabled(False)
        self.input_box.setPlaceholderText("  Dang xu ly...")

        self._ai_worker = AIWorker(
            user_input=text,
            process_fn=self._process_fn,
            semantic_fn=self._intercept_semantic_fn,
            last_response=self._last_response,
            request_origin=request_origin,
            parent=self,
        )
        self._ai_worker.sig_chunk.connect(self._on_ai_chunk)
        self._ai_worker.sig_sentence.connect(self._tts_ctrl.add_sentence)
        self._ai_worker.sig_engine.connect(self._on_ai_engine)
        self._ai_worker.sig_finished.connect(self._on_ai_finished)
        self._ai_worker.sig_error.connect(self._on_ai_error)
        self._ai_worker.finished.connect(lambda: setattr(self, "_ai_worker", None))
        self._ai_worker.finished.connect(self._ai_worker.deleteLater)
        self._ai_worker.start()
        self._tts_ctrl.start_streaming()

    def _on_ai_chunk(self, chunk: str) -> None:
        if self.status_label.isVisible():
            self.status_label.hide()
            self.result_box.show()
            self.result_box.clear()
        cursor = self.result_box.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        cursor.insertText(chunk)
        self.result_box.setTextCursor(cursor)

    def _on_ai_engine(self, engine_type: str) -> None:
        self.engine_badge.set_engine(engine_type)

    def _on_ai_finished(self, answer: str) -> None:
        self._last_response = answer
        self.status_label.hide()
        try:
            self.result_box.setMarkdown(answer)
        except Exception as e:
            logger.debug("[SpotlightWindow] setMarkdown fallback: %s", e)
            self.result_box.setPlainText(answer)
        self.result_box.show()
        self.header.set_status("ready")
        self.portrait.set_state("insight" if self._tts_ctrl.is_playing is False else "speaking")
        self.footer_bar.show()
        self.input_box.setEnabled(True)
        self.input_box.setPlaceholderText(PLACEHOLDER_TEXT)
        self.input_box.setFocus()
        self._tts_ctrl.stop_worker()

    def _on_ai_error(self, error_msg: str) -> None:
        self.status_label.hide()
        self._show_result(f"Lỗi: {error_msg}")
        self.header.set_status("ready")
        self.input_box.setEnabled(True)
        self.input_box.setPlaceholderText(PLACEHOLDER_TEXT)
        self.input_box.setFocus()

    def _is_busy(self) -> bool:
        ai_busy = False
        if self._ai_worker is not None:
            try:
                ai_busy = self._ai_worker.isRunning()
            except RuntimeError:
                self._ai_worker = None
        return ai_busy or self._voice_ctrl.is_worker_busy()

    def _show_result(self, text: str) -> None:
        self.result_box.setPlainText(text)
        self.result_box.show()
        self.footer_bar.show()
        self._expand_window()

    def _expand_window(self) -> None:
        self.footer_bar.show()
        if self.height() >= WINDOW_HEIGHT_MAX:
            return
        geo = self.geometry()
        self._anim.stop()
        self._anim.setStartValue(geo)
        self._anim.setEndValue(QRect(geo.x(), geo.y(), geo.width(), WINDOW_HEIGHT_MAX))
        self._anim.start()

    def _show_toast(self, message: str) -> None:
        try:
            from win11toast import toast

            toast("Digital Scholar", message[:200], duration="short")
        except Exception as e:
            logger.debug("[SpotlightWindow] Toast skipped: %s", e)

    def _setup_tts_player(self) -> None:
        """Khởi tạo QMediaPlayer cho TTSController (tương thích run_tests TEST 7)."""
        self._tts_ctrl.setup_player(QMediaPlayer(self))

    def _cleanup_tts_file(self, specific_file: Optional[str] = None) -> None:
        """Giải phóng file khóa bằng setSource(QUrl()) và xóa chunk tạm."""
        if not specific_file and self._tts_ctrl.player:
            self._tts_ctrl.player.stop()
            self._tts_ctrl.player.setSource(QUrl())
        self._tts_ctrl.cleanup_file(specific_file)

    def toggle_visibility(self) -> None:
        """Bật/tắt cửa sổ Spotlight qua hotkey toàn cục."""
        now = time.time()
        if hasattr(self, "_last_toggle_time") and now - self._last_toggle_time < 0.4:
            return
        self._last_toggle_time = now
        if self.isVisible():
            self.hide()
        else:
            self.show_and_focus()

    def show_and_focus(self) -> None:
        """Hiện cửa sổ tại màn hình đang chứa con trỏ chuột và focus vào ô nhập."""
        self.result_box.hide()
        self.status_label.hide()
        self.resize(WINDOW_WIDTH, WINDOW_HEIGHT_MIN)
        screen = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
        if screen:
            geo = screen.geometry()
            self.move(geo.x() + (geo.width() - WINDOW_WIDTH) // 2, geo.y() + int(geo.height() * 0.28))
        self.show()
        self.raise_()
        QTimer.singleShot(50, self.activateWindow)
        QTimer.singleShot(60, self.input_box.setFocus)

    def _setup_greeting_player(self) -> None:
        try:
            gpath = _resolve_greeting_path()
            if not gpath:
                self._greeting_player = None
                return
            self._greeting_player = QMediaPlayer(self)
            self._greeting_audio = QAudioOutput(self)
            self._greeting_player.setAudioOutput(self._greeting_audio)
            self._greeting_player.setSource(QUrl.fromLocalFile(gpath))
            self._greeting_player.mediaStatusChanged.connect(self._on_greeting_status)
        except Exception as e:
            logger.warning("[SpotlightWindow] Greeting player disabled: %s", e)
            self._greeting_player = None

    def _play_greeting(self) -> None:
        """Phát lời chào lúc khởi động (không chặn micro khi bấm hotkey thoại)."""
        if self._greeting_player and self._greeting_player.playbackState() != QMediaPlayer.PlaybackState.PlayingState:
            self._greeting_player.play()

    def _on_input_text_changed(self) -> None:
        if self._greeting_player and self._greeting_player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self._greeting_player.stop()
        self._tts_ctrl.stop_playback()

    def _on_greeting_status(self, status: QMediaPlayer.MediaStatus) -> None:
        if status == QMediaPlayer.MediaStatus.InvalidMedia:
            logger.debug("[SpotlightWindow] Greeting media invalid.")

    def _on_vad_stop(self) -> None:
        if self._voice_ctrl.is_recording:
            self.toggle_voice_recording()

    def _on_ptt_start(self) -> None:
        if self._voice_ctrl.is_recording or self._is_busy() or not self._voice_ctrl.has_recorder:
            return
        self.show_and_focus()
        self._voice_ctrl.start_ptt()

    def _on_ptt_stop(self) -> None:
        self._voice_ctrl.stop_ptt()

    def _on_voice_recording_started(self, mode: str) -> None:
        self.mic_btn.set_recording(True)
        self.visualizer.set_active(True)
        self.header.set_status("recording")
        self.portrait.set_state("listening")
        self.input_box.setEnabled(False)
        msg = "  🎧 Em đang nghe nè... (Nhả phím để gửi)" if mode == "ptt" else "  Đang lắng nghe... (Dừng nói để tự gửi)"
        self.input_box.setPlaceholderText(msg)

    def _on_voice_transcribing_started(self) -> None:
        self.mic_btn.set_recording(False)
        self.visualizer.set_active(False)
        self.header.set_status("transcribing")
        self.input_box.setEnabled(False)
        self.status_label.setText("   Đang giải mã giọng nói...")
        self.status_label.show()
        self._expand_window()

    def _on_voice_audio_empty(self, msg: str) -> None:
        self.status_label.hide()
        self.input_box.setEnabled(True)
        self.input_box.setPlaceholderText(PLACEHOLDER_TEXT)
        if msg:
            self._show_result(msg)

    def toggle_voice_recording(self) -> None:
        """Bật/tắt ghi âm tức thì khi nhấn Alt+V hoặc click nút Micro (không chờ câu chào)."""
        if not self._voice_ctrl.has_recorder:
            self.show_and_focus()
            self._show_result("Chức năng ghi âm chưa sẵn sàng (thiếu pyaudio).")
            return
        if self._voice_ctrl.is_recording:
            self._voice_ctrl.stop_vad_recording()
            return
        if self._is_busy():
            return
        if self._greeting_player and self._greeting_player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self._greeting_player.stop()

        if not self.isVisible():
            self.show_and_focus()
        self.input_box.setEnabled(False)
        self._voice_ctrl.start_recording_now()

    def _on_voice_finished(self, text: str) -> None:
        self.status_label.hide()
        self.input_box.setEnabled(True)
        self.input_box.setPlaceholderText(PLACEHOLDER_TEXT)
        self.input_box.setFocus()
        if not text:
            return
        if text.lower().startswith(("lỗi", "loi")):
            self._show_result(text)
            return
        cleaned = text.strip().strip(".,!?;:-")
        if len(cleaned) > 2:
            self.input_box.setText(cleaned)
            self._on_input_text_changed()
            self._pending_origin = "user_voice"
            self._on_submit()
        else:
            self._show_result("Không nghe rõ bạn nói gì. Vui lòng thử lại.")

    def keyPressEvent(self, event: Any) -> None:
        """Nhấn ESC để hủy VoiceWorker hoặc ẩn cửa sổ."""
        if event.key() == Qt.Key.Key_Escape:
            if self._voice_ctrl.cancel_active_worker():
                self.input_box.setEnabled(True)
                self.input_box.setPlaceholderText(PLACEHOLDER_TEXT)
            self.mic_btn.set_recording(False)
            self.visualizer.set_active(False)
            self.header.set_status("ready")
            self.hide()
        else:
            super().keyPressEvent(event)

    def closeEvent(self, event: Any) -> None:
        """Click nút đóng -> ẩn xuống khay hệ thống."""
        event.ignore()
        self.hide()

    def mousePressEvent(self, event: Any) -> None:
        """Hỗ trợ kéo cửa sổ frameless bằng chuột trái."""
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event: Any) -> None:
        """Di chuyển cửa sổ khi giữ chuột trái."""
        if event.buttons() == Qt.MouseButton.LeftButton and hasattr(self, "_drag_pos"):
            self.move(event.globalPosition().toPoint() - self._drag_pos)

    def cleanup(self) -> None:
        """Dọn dẹp Worker Thread và Media Player an toàn khi app thoát."""
        self._tts_ctrl.cleanup()
        if self._greeting_player:
            try:
                self._greeting_player.stop()
                self._greeting_player.setSource(QUrl())
                self._greeting_player.setAudioOutput(None)
                self._greeting_player.deleteLater()
            except RuntimeError as exc:
                logger.debug("[SpotlightWindow] greeting_player cleanup: %s", exc)
            self._greeting_player = None
            self._greeting_audio = None
        worker = self._ai_worker
        self._ai_worker = None
        if worker is not None:
            try:
                if worker.isRunning():
                    worker.requestInterruption()
                    worker.quit()
                    worker.wait(1000)
            except RuntimeError as exc:
                logger.debug("[SpotlightWindow] ai_worker cleanup: %s", exc)
        self._voice_ctrl.cleanup()
        logger.info("[SpotlightWindow] Da don sach worker threads va pyaudio.")
