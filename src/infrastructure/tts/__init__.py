"""
src/infrastructure/tts/__init__.py — Factory khởi tạo ITTSProvider từ .env (TTS_PROVIDER=edge|vieneu).
"""
from typing import Optional

from src.core.interfaces import ITTSProvider
from src.infrastructure.tts.edge_tts_provider import EdgeTTSProvider
from src.infrastructure.tts.vieneu_tts_provider import VieNeuONNXTTSProvider
from src.shared.config import TTS_PROVIDER


def create_tts_provider(
    preferred: Optional[str] = None,
    ref_audio: Optional[str] = None,
) -> ITTSProvider:
    """Trả về adapter ITTSProvider phù hợp (mặc định EdgeTTSProvider, fallback an toàn)."""
    choice = (preferred or TTS_PROVIDER or "edge").strip().lower()
    if choice == "vieneu":
        return VieNeuONNXTTSProvider(ref_audio=ref_audio, fallback=EdgeTTSProvider())
    return EdgeTTSProvider()


__all__ = ["EdgeTTSProvider", "VieNeuONNXTTSProvider", "create_tts_provider"]
