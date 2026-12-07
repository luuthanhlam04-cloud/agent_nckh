"""
src/infrastructure/tts/vieneu_tts_provider.py — Adapter VieNeu-TTS ONNX CPU FP32 (0 CUDA) với Fallback.
"""
import importlib.util
import logging
import os
import tempfile
from typing import Any, Optional

from src.core.interfaces import ITTSProvider
from src.infrastructure.tts.edge_tts_provider import EdgeTTSProvider

logger = logging.getLogger("VieNeuTTSProvider")


class VieNeuONNXTTSProvider(ITTSProvider):
    """
    Adapter chạy cục bộ VieNeu-TTS v3 Turbo qua ONNX Runtime CPU FP32.
    Tự động thoái lui an toàn về EdgeTTSProvider nếu gói `vieneu` hoặc trọng số chưa được cài đặt.
    """

    def __init__(
        self,
        ref_audio: Optional[str] = None,
        fallback: Optional[ITTSProvider] = None,
    ) -> None:
        self._ref_audio = ref_audio
        self._fallback = fallback or EdgeTTSProvider()
        self._engine: Any = None

    @property
    def provider_name(self) -> str:
        return "vieneu"

    def is_available(self) -> bool:
        """Kiểm tra gói `vieneu` và `onnxruntime` đã cài hay chưa (không crash)."""
        has_onnx = importlib.util.find_spec("onnxruntime") is not None
        has_vieneu = importlib.util.find_spec("vieneu") is not None
        return has_onnx and has_vieneu

    def _ensure_engine(self) -> Any:
        if self._engine is None:
            import vieneu  # type: ignore[import-not-found]

            cls = getattr(vieneu, "VieNeuTTS", None) or getattr(vieneu, "TTS", None)
            if cls is None:
                raise RuntimeError("Không tìm thấy class VieNeuTTS trong gói vieneu.")
            self._engine = cls(backend="onnx", precision="fp32")
        return self._engine

    def synthesize(
        self,
        text: str,
        output_path: Optional[str] = None,
        voice: Optional[str] = None,
        rate: Optional[str] = None,
        pitch: Optional[str] = None,
    ) -> Optional[str]:
        """Tổng hợp WAV qua ONNX CPU; tự động fallback sang Edge-TTS nếu thiếu model/lỗi."""
        if not text or not text.strip():
            return None
        if not self.is_available():
            logger.info("[VieNeuTTS] Chưa cài gói vieneu ONNX — tự động chuyển sang Edge-TTS.")
            return self._fallback.synthesize(text, output_path=output_path, voice=voice, rate=rate, pitch=pitch)

        target_path = output_path
        if not target_path:
            fd, target_path = tempfile.mkstemp(suffix=".wav")
            os.close(fd)
        try:
            engine = self._ensure_engine()
            engine.synthesize_to_file(text=text, output_path=target_path, ref_audio=self._ref_audio)
            if os.path.exists(target_path) and os.path.getsize(target_path) > 0:
                return target_path
        except Exception as e:
            logger.warning("[VieNeuTTS] Lỗi runtime (%s) — fallback sang Edge-TTS.", e)
        return self._fallback.synthesize(text, output_path=None, voice=voice, rate=rate, pitch=pitch)
