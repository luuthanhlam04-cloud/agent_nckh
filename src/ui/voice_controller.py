"""
src/ui/voice_controller.py — Controller quản lý thu âm PTT/VAD (Live STT) và VoiceWorker.
Tách thao tác mở WebSocket/mạng GeminiLiveSTT sang thread riêng dùng queue không chặn luồng PyAudio.
"""
import logging
import os
import queue
import threading
from typing import Any, Optional

from PyQt6.QtCore import QObject, pyqtSignal

from src.ui.workers import VoiceWorker

logger = logging.getLogger("SpotlightUI")


class _AsyncLiveStreamBridge:
    """Cầu nối non-blocking từ PyAudio thread sang GeminiLiveSTT WebSocket thread."""

    def __init__(self, stt_factory: Optional[Any] = None, connect_timeout: float = 3.0) -> None:
        self._stt_factory = stt_factory
        self._connect_timeout = connect_timeout
        self._q: queue.Queue[Optional[bytes]] = queue.Queue(maxsize=128)
        self._live_stt: Any = None
        self._cancel_token: Any = None
        self._ready = threading.Event()
        self._failed = threading.Event()
        self._thread: Optional[threading.Thread] = None

    @property
    def live_stt(self) -> Any:
        return self._live_stt if (self._ready.is_set() and not self._failed.is_set()) else None

    @property
    def cancel_token(self) -> Any:
        return self._cancel_token

    def start(self) -> None:
        self._thread = threading.Thread(target=self._worker, name="LiveSTTConnect", daemon=True)
        self._thread.start()

    def _worker(self) -> None:
        try:
            if self._stt_factory is not None:
                self._live_stt, self._cancel_token = self._stt_factory()
            else:
                from src.ui.voice_engine import CancelToken, GeminiLiveSTT

                self._live_stt = GeminiLiveSTT()
                self._cancel_token = CancelToken()
            self._live_stt.start_streaming(cancel_token=self._cancel_token)
            self._ready.set()
            while True:
                try:
                    chunk = self._q.get(timeout=0.5)
                except queue.Empty:
                    if self._failed.is_set():
                        break
                    continue
                if chunk is None:
                    break
                self._live_stt.push(chunk)
        except Exception as exc:
            logger.warning("[VoiceController] Live STT thread fallback batch: %s", exc)
            self._live_stt = None
            self._failed.set()
            self._ready.set()

    def push_nonblocking(self, data: bytes) -> None:
        if self._failed.is_set():
            return
        try:
            self._q.put_nowait(data)
        except queue.Full:
            try:
                self._q.get_nowait()
                self._q.put_nowait(data)
            except queue.Empty as exc:
                logger.debug("[VoiceController] queue empty while dropping stale chunk: %s", exc)

    def stop(self) -> None:
        try:
            self._q.put_nowait(None)
        except queue.Full:
            self._failed.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=min(1.0, self._connect_timeout))
        if self._live_stt is not None:
            try:
                self._live_stt.stop()
            except Exception as exc:
                logger.debug("[VoiceController] stop live_stt: %s", exc)


class VoiceController(QObject):
    """Điều phối VoiceRecorder, phiên GeminiLiveSTT (PTT/VAD) và VoiceWorker."""

    sig_recording_started = pyqtSignal(str)
    sig_transcribing_started = pyqtSignal()
    sig_transcript_ready = pyqtSignal(str)
    sig_audio_empty = pyqtSignal(str)
    sig_audio_level = pyqtSignal(float)
    sig_vad_stopped = pyqtSignal()

    def __init__(self, parent: Optional[QObject] = None, live_factory: Any = None) -> None:
        super().__init__(parent)
        self._is_recording: bool = False
        self._mode: str = "vad"
        self._live_factory = live_factory
        self._stream_bridge: Optional[_AsyncLiveStreamBridge] = None
        self._voice_worker: Optional[VoiceWorker] = None
        self._voice_recorder = self._init_recorder()

    def _init_recorder(self) -> Any:
        try:
            from src.ui.voice_engine import VoiceRecorder

            return VoiceRecorder(
                on_silence_detected=lambda: self.sig_vad_stopped.emit(),
                on_level=lambda lvl: self.sig_audio_level.emit(lvl),
                on_speech_start=self._on_vad_speech_confirmed,
                ignore_initial_ms=150,
            )
        except ImportError:
            logger.warning("[VoiceController] Khong the nap VoiceRecorder (thieu pyaudio).")
            return None

    @property
    def has_recorder(self) -> bool:
        """Trả về True nếu PyAudio/VoiceRecorder khả dụng."""
        return self._voice_recorder is not None

    @property
    def is_recording(self) -> bool:
        """Trả về True nếu micro đang thu âm."""
        return self._is_recording

    def is_worker_busy(self) -> bool:
        """Kiểm tra VoiceWorker có đang chạy giải mã hay không."""
        if self._voice_worker is None:
            return False
        try:
            return self._voice_worker.isRunning()
        except RuntimeError:
            self._voice_worker = None
            return False

    def start_ptt(self) -> bool:
        """Bắt đầu giữ phím nói (PTT) kèm streaming GeminiLiveSTT không chặn audio thread."""
        if not self._voice_recorder or self._is_recording:
            return False
        self._mode = "ptt"
        self._is_recording = True
        self._open_live_stream()
        self._voice_recorder.start_recording()
        self.sig_recording_started.emit("ptt")
        logger.info("[VoiceController] [PTT] Bat dau ghi am.")
        return True

    def stop_ptt(self) -> bool:
        """Nhả phím nói (PTT) và đẩy audio sang VoiceWorker."""
        if not self._is_recording:
            return False
        self._is_recording = False
        self.sig_transcribing_started.emit()
        audio_bytes = self._voice_recorder.stop_recording()
        live_stt, cancel_tok = self._close_live_bridge()
        if audio_bytes or live_stt:
            self._launch_voice_worker(audio_bytes or b"", live_stt, cancel_tok)
            return True
        self.sig_audio_empty.emit("")
        return False

    def start_recording_now(self) -> bool:
        """Bật micro ngay lập tức ở chế độ VAD (mở Live STT khi xác nhận >= 250ms speech)."""
        if not self._voice_recorder:
            self._is_recording = False
            return False
        self._mode = "vad"
        self._stream_bridge = None
        if hasattr(self._voice_recorder, "_on_chunk"):
            self._voice_recorder._on_chunk = None
        self._is_recording = True
        self._voice_recorder.start_recording()
        self.sig_recording_started.emit("vad")
        return True

    def _on_vad_speech_confirmed(self) -> None:
        """Mở GeminiLiveSTT trên background thread khi VAD xác nhận tiếng nói >= 250ms."""
        if self._mode != "vad" or self._stream_bridge is not None:
            return
        self._open_live_stream()

    def stop_vad_recording(self) -> bool:
        """Dừng thu âm chế độ VAD và giải mã qua Live STT (hoặc fallback batch)."""
        self._is_recording = False
        self.sig_transcribing_started.emit()
        audio_bytes = self._voice_recorder.stop_recording()
        live_stt, cancel_tok = self._close_live_bridge()
        if audio_bytes or live_stt:
            self._launch_voice_worker(audio_bytes or b"", live_stt, cancel_tok)
            return True
        self.sig_audio_empty.emit("Lỗi: Không nhận được dữ liệu âm thanh.")
        return False

    def cancel_active_worker(self) -> bool:
        """Hủy VoiceWorker đang giải mã khi người dùng nhấn ESC."""
        if self._stream_bridge is not None:
            self._close_live_bridge()
        if self._voice_worker and self._voice_worker.isRunning():
            self._voice_worker.cancel()
            self._is_recording = False
            return True
        self._is_recording = False
        return False

    def _open_live_stream(self) -> None:
        bridge = _AsyncLiveStreamBridge(stt_factory=self._live_factory)
        self._stream_bridge = bridge
        bridge.start()
        if self._voice_recorder is not None:
            self._voice_recorder._on_chunk = bridge.push_nonblocking

    def _close_live_bridge(self) -> tuple[Any, Any]:
        if self._voice_recorder is not None and hasattr(self._voice_recorder, "_on_chunk"):
            self._voice_recorder._on_chunk = None
        if self._stream_bridge is None:
            return None, None
        bridge = self._stream_bridge
        self._stream_bridge = None
        bridge.stop()
        return bridge.live_stt, bridge.cancel_token

    def _launch_voice_worker(self, audio_bytes: bytes, live_stt: Any, cancel_token: Any) -> None:
        self._voice_worker = VoiceWorker(
            audio_bytes=audio_bytes,
            parent=self,
            live_stt=live_stt,
        )
        if cancel_token:
            self._voice_worker._cancel_token = cancel_token
        self._voice_worker.sig_finished.connect(self._on_worker_finished)
        self._voice_worker.finished.connect(lambda: setattr(self, "_voice_worker", None))
        self._voice_worker.finished.connect(self._voice_worker.deleteLater)
        self._voice_worker.start()

    def _on_worker_finished(self, text: str) -> None:
        self._voice_worker = None
        self._is_recording = False
        self.sig_transcript_ready.emit(text)

    def cleanup(self) -> None:
        """Dọn dẹp VoiceWorker, bridge WebSocket, temp WAV và PyAudio khi tắt app."""
        self._close_live_bridge()
        worker = self._voice_worker
        self._voice_worker = None
        if worker is not None:
            try:
                if worker.isRunning():
                    worker.cancel()
                    worker.wait(800)
            except RuntimeError as exc:
                logger.debug("[VoiceController] voice_worker cleanup: %s", exc)
            path = getattr(worker, "_audio_path", None)
            if path and os.path.exists(path):
                try:
                    os.remove(path)
                except OSError as e:
                    logger.warning("[VoiceController] Khong xoa duoc WAV temp: %s", e)

        if self._voice_recorder:
            try:
                self._voice_recorder.cleanup()
            except Exception as e:
                logger.debug("[VoiceController] cleanup recorder: %s", e)
