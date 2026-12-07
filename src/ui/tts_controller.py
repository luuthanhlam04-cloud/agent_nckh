"""
src/ui/tts_controller.py — Controller quản lý TTSWorker & QMediaPlayer playlist.
Tách khỏi SpotlightWindow để tuân thủ ngưỡng LongClass/GodFile.
"""
import logging
import os
import re
from typing import Any, List, Optional

from PyQt6.QtCore import QObject, QTimer, QUrl, pyqtSignal
from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer

from src.ui.styles import TTS_MAX_CHARS
from src.ui.workers import TTSWorker

logger = logging.getLogger("SpotlightUI")


class TTSController(QObject):
    """Điều phối tổng hợp giọng nói (TTSWorker) và hàng đợi phát QMediaPlayer."""

    sig_playback_started = pyqtSignal()
    sig_playback_finished = pyqtSignal()

    def __init__(self, parent: Optional[QObject] = None, tts_provider: Any = None) -> None:
        super().__init__(parent)
        self._tts_provider = tts_provider
        self._tts_worker: Optional[TTSWorker] = None
        self._tts_player: Optional[QMediaPlayer] = None
        self._tts_audio: Optional[QAudioOutput] = None
        self._tts_playlist: List[str] = []
        self._is_playing_tts: bool = False
        self._current_tts_file: str = ""

    @property
    def is_playing(self) -> bool:
        """Trả về True nếu âm thanh TTS đang phát."""
        return self._is_playing_tts

    @property
    def player(self) -> Optional[QMediaPlayer]:
        """Trả về QMediaPlayer hiện tại."""
        return self._tts_player

    def setup_player(self, player: Optional[QMediaPlayer] = None) -> None:
        """Khởi tạo QMediaPlayer để phát Audio TTS AI trả lời."""
        try:
            self._tts_player = player or QMediaPlayer(self)
            self._tts_audio = QAudioOutput(self)
            self._tts_audio.setVolume(1.0)
            self._tts_player.setAudioOutput(self._tts_audio)
            self._tts_player.mediaStatusChanged.connect(self._on_tts_status_changed)
            self._current_tts_file = ""
            logger.info("[TTSController] Da setup QMediaPlayer cho TTS.")
        except Exception as e:
            logger.warning("[TTSController] Khong the nap QMediaPlayer TTS: %s", e, exc_info=True)
            self._tts_player = None

    def cleanup_file(self, specific_file: Optional[str] = None) -> None:
        """Giải phóng file lock trên Windows và xóa các chunk MP3 tạm."""
        if specific_file:
            if os.path.exists(specific_file):
                try:
                    os.remove(specific_file)
                    logger.debug("[TTSController] Da xoa chunk TTS: %s", specific_file)
                except Exception as e:
                    logger.warning("[TTSController] Khong the xoa chunk TTS: %s", e, exc_info=True)
            return

        if self._tts_player:
            self._tts_player.stop()
            self._tts_player.setSource(QUrl())

        files_to_delete = list(self._tts_playlist)
        if self._current_tts_file:
            files_to_delete.append(self._current_tts_file)

        self._tts_playlist.clear()
        self._is_playing_tts = False
        self._current_tts_file = ""

        for fpath in files_to_delete:
            if os.path.exists(fpath):
                try:
                    os.remove(fpath)
                except Exception as e:
                    logger.warning("[TTSController] Khong the xoa file TTS %s: %s", fpath, e, exc_info=True)

    def start_streaming(self) -> None:
        """Khởi động TTSWorker chế độ luồng (Queue) để chuẩn bị nhận câu từ AIWorker."""
        if self._tts_worker is not None:
            try:
                self._tts_worker.stop()
                self._tts_worker.sig_chunk_ready.disconnect()
                self._tts_worker.sig_done.disconnect()
            except Exception as e:
                logger.debug("[TTSWorker] Loi disconnect: %s", e)
            self._tts_worker = None

        self.cleanup_file()
        self._tts_worker = TTSWorker(parent=self, tts_provider=self._tts_provider)
        self._tts_worker.sig_chunk_ready.connect(self._on_tts_chunk_ready)
        self._tts_worker.finished.connect(lambda: setattr(self, "_tts_worker", None))
        self._tts_worker.finished.connect(self._tts_worker.deleteLater)
        self._tts_worker.start()

    def add_sentence(self, sentence: str) -> None:
        """Đẩy thêm 1 câu vào hàng đợi tổng hợp TTS."""
        if self._tts_worker is not None:
            self._tts_worker.add_sentence(sentence)

    def stop_worker(self) -> None:
        """Báo hiệu đã hết câu mới cho TTSWorker."""
        if self._tts_worker is not None:
            self._tts_worker.stop()

    def start_tts(self, text: str) -> None:
        """Khởi động TTSWorker cho text ngắn hoặc đọc nguyên khối."""
        if not text or text == "REPEAT_LAST_VOICE":
            return
        if text.lower().startswith("lỗi") or text.lower().startswith("loi"):
            logger.warning("[TTSController] Bo qua TTS cho thong bao loi.")
            return

        clean_tts = re.sub(r"[*_#`~]", "", text).strip()
        if not clean_tts:
            return

        self.start_streaming()
        self._tts_worker.add_sentence(clean_tts[:TTS_MAX_CHARS])
        self._tts_worker.stop()

    def stop_playback(self) -> None:
        """Dừng phát audio ngay lập tức nếu đang nói."""
        if self._tts_player and self._tts_player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self._tts_player.stop()
            self.cleanup_file()

    def _on_tts_chunk_ready(self, path: str) -> None:
        if not path:
            return
        self._tts_playlist.append(path)
        if not self._is_playing_tts:
            self._play_next_tts_chunk()

    def _play_next_tts_chunk(self) -> None:
        if not self._tts_playlist:
            self._is_playing_tts = False
            self._current_tts_file = ""
            self.sig_playback_finished.emit()
            return

        self._is_playing_tts = True
        path = self._tts_playlist.pop(0)
        self._current_tts_file = path
        self.sig_playback_started.emit()

        if self._tts_player:
            self._tts_player.setSource(QUrl.fromLocalFile(path))
            self._tts_player.play()
        else:
            os.startfile(path)
            self._is_playing_tts = False

    def _on_tts_status_changed(self, status: QMediaPlayer.MediaStatus) -> None:
        if status in (
            QMediaPlayer.MediaStatus.EndOfMedia,
            QMediaPlayer.MediaStatus.InvalidMedia,
        ):
            old_file = self._current_tts_file
            self._current_tts_file = ""
            self._play_next_tts_chunk()
            if old_file:
                QTimer.singleShot(300, lambda f=old_file: self.cleanup_file(f))

    def cleanup(self) -> None:
        """Dọn worker thread và QMediaPlayer an toàn khi thoát ứng dụng."""
        self.cleanup_file()
        if self._tts_player is not None:
            try:
                self._tts_player.setSource(QUrl())
                self._tts_player.setAudioOutput(None)
            except RuntimeError as exc:
                logger.debug("[TTSController] player detach: %s", exc)
        worker = self._tts_worker
        self._tts_worker = None
        if worker is not None:
            try:
                worker.stop()
                if worker.isRunning():
                    worker.quit()
                    worker.wait(1000)
            except RuntimeError as exc:
                logger.debug("[TTSController] worker cleanup: %s", exc)
