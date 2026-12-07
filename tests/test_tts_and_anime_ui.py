"""
tests/test_tts_and_anime_ui.py — Kiểm định LaTeX TTS Sanitizer, ITTSProvider, Voice Pack & Moonlit HUD.
"""
import importlib.util
import os
import shutil
import tempfile
import unittest
import wave
import struct
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

from src.infrastructure.tts import EdgeTTSProvider, VieNeuONNXTTSProvider, create_tts_provider
from src.ui.spotlight import SpotlightWindow
from src.ui.widgets import CharacterPortraitWidget, ParticleOverlayWidget
from src.utils.tts_sanitizer import sanitize_for_tts, split_first_clause
from tools.voice_studio import build_voice_pack, load_voice_pack, trim_wav_with_vad

_APP = QApplication.instance() or QApplication([])
ROOT_DIR = Path(__file__).resolve().parent.parent


class TestTTSAndAnimeUI(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_sanitizer_latex_frac_alpha_and_citations_urls(self) -> None:
        raw = r"Ta có $\alpha + \beta = \frac{1}{2}$ xem [1, 4] tại https://arxiv.org/abs/2309.15217 ngày 05/12/2026."
        clean = sanitize_for_tts(raw)
        self.assertIn("alpha", clean)
        self.assertIn("beta", clean)
        self.assertIn("1 phần 2", clean)
        self.assertNotIn("[1, 4]", clean)
        self.assertNotIn("https://", clean)
        self.assertIn("đường dẫn tham khảo", clean)
        self.assertIn("ngày 05 tháng 12 năm 2026", clean)

    def test_first_clause_split(self) -> None:
        long_sent = "Phương pháp GraphRAG kết hợp truy xuất vector và đồ thị, giúp giữ nguyên trích dẫn theo trang."
        parts = split_first_clause(long_sent, min_chars=25)
        self.assertEqual(len(parts), 2)
        self.assertTrue(parts[0].endswith(","))

    def test_edge_provider_and_vieneu_fallback(self) -> None:
        p_edge = create_tts_provider("edge")
        self.assertIsInstance(p_edge, EdgeTTSProvider)
        self.assertEqual(p_edge.provider_name, "edge")

        fallback_edge = EdgeTTSProvider()
        with patch.object(VieNeuONNXTTSProvider, "is_available", return_value=False), patch.object(
            fallback_edge, "synthesize", return_value="fallback.mp3"
        ) as mock_syn:
            p_vn = VieNeuONNXTTSProvider(fallback=fallback_edge)
            out = p_vn.synthesize("Xin chào")
            self.assertEqual(out, "fallback.mp3")
            mock_syn.assert_called_once()

    def test_voice_pack_json_roundtrip_and_vad_trim(self) -> None:
        pack_path = build_voice_pack("moonlit", "Moonlit Scholar", base_dir=self.tmp)
        loaded = load_voice_pack(pack_path)
        self.assertEqual(loaded["char_id"], "moonlit")
        self.assertEqual(loaded["provider"], "edge")

        # Synthesize 4 seconds of clean WAV mono 16kHz and test Silero VAD trimmer
        in_wav = self.tmp / "sample.wav"
        out_wav = self.tmp / "trimmed.wav"
        with wave.open(str(in_wav), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(16000)
            wf.writeframes(struct.pack("<" + "h" * (16000 * 4), *([0] * (16000 * 4))))
        res = trim_wav_with_vad(in_wav, out_wav, min_sec=1.0, max_sec=3.0)
        self.assertTrue(out_wav.exists())
        self.assertLessEqual(res["duration_sec"], 3.0)

    def test_zero_slop_hits(self) -> None:
        spec = importlib.util.spec_from_file_location(
            "render_ui_preview",
            str(ROOT_DIR / ".agents" / "skills" / "scholar-anime-ui" / "scripts" / "render_ui_preview.py"),
        )
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)  # type: ignore[union-attr]
        self.assertEqual(mod.run_slop_lint(), 0)

    def test_five_portrait_states_and_fallback_crest(self) -> None:
        portrait = CharacterPortraitWidget(pack_id="missing_pack", assets_dir=self.tmp)
        for st in ("idle", "listening", "thinking", "speaking", "insight"):
            portrait.set_state(st)
            self.assertEqual(portrait.current_state, st)
            self.assertFalse(portrait.has_custom_pixmap)

    def test_hide_stops_particle_timer_and_disabled_flag(self) -> None:
        win = SpotlightWindow(particles_enabled=True)
        self.addCleanup(win.cleanup)
        win.show()
        _APP.processEvents()
        self.assertTrue(win.particles._timer.isActive())
        win.hide()
        _APP.processEvents()
        self.assertFalse(win.particles._timer.isActive())

        off_overlay = ParticleOverlayWidget(enabled=False)
        off_overlay.start_particles()
        self.assertFalse(off_overlay._timer.isActive())


if __name__ == "__main__":
    unittest.main()
