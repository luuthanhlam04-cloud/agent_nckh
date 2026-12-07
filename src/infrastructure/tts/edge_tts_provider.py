"""
src/infrastructure/tts/edge_tts_provider.py — Adapter Azure Edge-TTS triển khai ITTSProvider.
"""
import asyncio
import logging
import os
import tempfile
import time
from typing import Optional

from src.core.interfaces import ITTSProvider
from src.shared.config import TTS_PITCH, TTS_RATE, TTS_VOICE

logger = logging.getLogger("EdgeTTSProvider")

try:
    import edge_tts as _edge_tts_mod

    _EDGE_AVAILABLE = True
except ImportError:
    _edge_tts_mod = None
    _EDGE_AVAILABLE = False


class EdgeTTSProvider(ITTSProvider):
    """Nhà cung cấp TTS đám mây qua thư viện edge-tts."""

    def __init__(
        self,
        voice: str = TTS_VOICE,
        rate: str = TTS_RATE,
        pitch: str = TTS_PITCH,
    ) -> None:
        self._voice = voice
        self._rate = rate
        self._pitch = pitch

    @property
    def provider_name(self) -> str:
        return "edge"

    def is_available(self) -> bool:
        """Trả về True nếu package edge-tts khả dụng."""
        return _EDGE_AVAILABLE

    async def _async_save(self, text: str, path: str, voice: str, rate: str, pitch: str) -> None:
        kwargs = {"voice": voice}
        if rate and rate != "+0%":
            kwargs["rate"] = rate
        if pitch and pitch != "+0Hz":
            kwargs["pitch"] = pitch
        try:
            await _edge_tts_mod.Communicate(text, **kwargs).save(path)
        except Exception as e:
            logger.warning("[EdgeTTS] Retry với cấu hình mặc định: %s", e)
            await _edge_tts_mod.Communicate(text, voice=voice).save(path)

    def synthesize(
        self,
        text: str,
        output_path: Optional[str] = None,
        voice: Optional[str] = None,
        rate: Optional[str] = None,
        pitch: Optional[str] = None,
    ) -> Optional[str]:
        """Tổng hợp văn bản thành MP3 và trả về đường dẫn file."""
        if not _EDGE_AVAILABLE or not text or not text.strip():
            return None

        target_path = output_path
        if not target_path:
            fd, target_path = tempfile.mkstemp(suffix=".mp3")
            os.close(fd)

        t0 = time.perf_counter()
        loop = asyncio.new_event_loop()
        try:
            loop.run_until_complete(
                self._async_save(
                    text,
                    target_path,
                    voice or self._voice,
                    rate or self._rate,
                    pitch or self._pitch,
                )
            )
            size = os.path.getsize(target_path) if os.path.exists(target_path) else 0
            if size == 0:
                return None
            logger.info("[Metrics] TTS_chunk=%.0fms (size=%d bytes)", (time.perf_counter() - t0) * 1000, size)
            return target_path
        except Exception as e:
            logger.warning("[EdgeTTS] Lỗi tổng hợp âm thanh: %s", e)
            return None
        finally:
            loop.close()
