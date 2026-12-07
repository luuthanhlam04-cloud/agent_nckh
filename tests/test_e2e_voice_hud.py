"""
tests/test_e2e_voice_hud.py — E2E Acceptance Test 5 & Watchdog Filtering + DOCX Lock Fallback.
Kiểm chứng: VoiceController non-blocking WebSocket thread, TTSController -> CharacterPortraitWidget,
RequestOrigin="user_voice" từ HUD tới Coordinator, Watchdog lọc đúng 01_Inbox, và DOCX PermissionError.
"""
import asyncio
import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

from src.services.docx_exporter import DocxExporter
from src.ui.spotlight import SpotlightWindow
from src.ui.voice_controller import VoiceController
from src.ui.widgets import CharacterPortraitWidget
from src.utils.watchdog_listener import InboxEventHandler
from watchdog.events import FileCreatedEvent

_APP = QApplication.instance() or QApplication([])


class TestE2EVoiceHUDAndRuntime(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="e2e_hud_"))
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))

    def test_e2e_5_tts_drives_portrait_and_voice_preserves_origin(self) -> None:
        captured_payloads = []

        def _fake_process(payload):
            captured_payloads.append(payload)
            yield "Đã nhận qua voice."

        win = SpotlightWindow(process_fn=_fake_process, particles_enabled=False)

        def _teardown_win() -> None:
            win.cleanup()
            win.deleteLater()
            _APP.processEvents()

        self.addCleanup(_teardown_win)

        # TTSController playback started -> speaking; finished -> idle
        win._tts_ctrl.sig_playback_started.emit()
        self.assertEqual(win.portrait.current_state, "speaking")
        win._tts_ctrl.sig_playback_finished.emit()
        self.assertEqual(win.portrait.current_state, "idle")

        # Alias "caution" -> "insight"
        p = CharacterPortraitWidget()
        p.set_state("caution")
        self.assertEqual(p.current_state, "insight")

        # _on_voice_finished() phải giữ request_origin="user_voice" tới process_fn
        win._on_voice_finished("tóm tắt bài báo attention.")
        deadline = time.time() + 3.0
        while (not captured_payloads or win._ai_worker is not None) and time.time() < deadline:
            _APP.processEvents()
            time.sleep(0.02)
        self.assertEqual(len(captured_payloads), 1)
        self.assertIsInstance(captured_payloads[0], dict)
        self.assertEqual(captured_payloads[0]["request_origin"], "user_voice")

    def test_e2e_5_voice_websocket_timeout_does_not_block_audio_thread(self) -> None:
        def _slow_failing_stt():
            time.sleep(0.25)
            raise ConnectionError("WebSocket handshake timeout")

        vc = VoiceController(live_factory=_slow_failing_stt)
        self.addCleanup(vc.cleanup)
        vc._open_live_stream()
        t0 = time.perf_counter()
        vc._voice_recorder._on_chunk(b"\x01\x02" * 288)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.assertLess(elapsed_ms, 20.0)
        live_stt, _tok = vc._close_live_bridge()
        self.assertIsNone(live_stt)

    def test_watchdog_never_touches_cognitive_profile_stray_md(self) -> None:
        inbox = self.tmp / "01_Inbox"
        prof_dir = self.tmp / "00_Cognitive_Profile"
        inbox.mkdir()
        prof_dir.mkdir()
        stray_md = prof_dir / "ScratchNotes.md"
        stray_md.write_text("# My scratch", encoding="utf-8")

        loop = asyncio.new_event_loop()
        self.addCleanup(loop.close)
        q: asyncio.Queue = asyncio.Queue()
        handler = InboxEventHandler(
            queue=q,
            loop=loop,
            inbox_path=str(inbox),
            profile_path=str(prof_dir / "User_Profile.md"),
        )
        handler.on_created(FileCreatedEvent(str(stray_md)))
        self.assertTrue(q.empty())

    def test_docx_permission_error_saves_timestamped_fallback(self) -> None:
        exporter = DocxExporter(orchestrator=None)
        from docx import Document

        doc = Document()
        doc.add_paragraph("Test fallback")
        target = str(self.tmp / "locked_report.docx")

        orig_replace = os.replace
        calls = {"n": 0}

        def _locked_first_replace(src: str, dst: str) -> None:
            calls["n"] += 1
            if calls["n"] == 1:
                raise PermissionError("File locked by Microsoft Word")
            orig_replace(src, dst)

        with patch("src.services.docx_exporter.os.replace", side_effect=_locked_first_replace):
            saved = exporter._save_doc_atomic(doc, target)
        self.assertNotEqual(saved, target)
        self.assertTrue(os.path.exists(saved))


if __name__ == "__main__":
    unittest.main()
