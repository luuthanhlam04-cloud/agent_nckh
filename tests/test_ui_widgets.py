"""
tests/test_ui_widgets.py — Unit tests for Jarvis HUD Custom UI Widgets.
"""
import sys
import unittest
from PyQt6.QtWidgets import QApplication

# Ensure QApplication exists in test environment
app = QApplication.instance()
if app is None:
    app = QApplication(sys.argv)

from src.ui.widgets import (
    VoiceVisualizerWidget,
    ModernMicButton,
    StatusHeaderWidget,
    EngineBadgeBar,
)
from src.ui.styles import THEME_MODE


class TestUIWidgets(unittest.TestCase):
    def test_voice_visualizer_state(self):
        viz = VoiceVisualizerWidget()
        self.assertFalse(viz._is_active)
        viz.set_active(True)
        self.assertTrue(viz._is_active)
        self.assertTrue(viz._timer.isActive())

        # Test audio level integration
        viz.set_audio_level(0.9)
        self.assertGreater(viz._energy_level, 0.4)

        viz.set_active(False)
        self.assertFalse(viz._is_active)
        self.assertFalse(viz._timer.isActive())

    def test_modern_mic_button(self):
        btn = ModernMicButton()
        expected_idle_icon = "🌸" if THEME_MODE == "wibu" else "🎙️"
        self.assertFalse(btn._is_recording)
        self.assertEqual(btn.text(), expected_idle_icon)

        btn.set_recording(True)
        self.assertTrue(btn._is_recording)
        self.assertEqual(btn.text(), "⏹")

        btn.set_recording(False)
        self.assertFalse(btn._is_recording)
        self.assertEqual(btn.text(), expected_idle_icon)

    def test_status_header_widget(self):
        header = StatusHeaderWidget()
        header.set_status("recording")
        self.assertIn("ĐANG NGHE", header.status_badge.text())

        header.set_status("thinking")
        self.assertIn("SUY LUẬN", header.status_badge.text())

        header.set_status("ready")
        self.assertIn("SẴN SÀNG", header.status_badge.text())

    def test_engine_badge_bar(self):
        bar = EngineBadgeBar()
        bar.set_engine("desktop")
        self.assertIn("THAO TÁC TỨC THÌ", bar.chip_label.text())

        bar.set_engine("rag")
        self.assertIn("KHO TRI THỨC HỌC THUẬT", bar.chip_label.text())

        bar.set_engine("socratic")
        self.assertIn("SOCRATIC", bar.chip_label.text())

        bar.clear()
        self.assertTrue(bar.isHidden())


if __name__ == "__main__":
    unittest.main()

