"""
src/ui/styles.py — Moonlit Visual Novel Theme, Champagne-Gold Filigree Palette & QSS.
Toàn bộ sắc độ được tinh chỉnh cho việc đọc nghiên cứu dài giờ (nền nhung đêm #120F21, ngà ấm #FFF8F0).
"""
from PyQt6.QtGui import QColor

from src.shared.config import PARTICLES_ENABLED, THEME_MODE, TTS_PITCH, TTS_RATE, TTS_VOICE, VOICE_PACK_ID

WINDOW_WIDTH = 720
WINDOW_HEIGHT_MIN = 132
WINDOW_HEIGHT_MAX = 460
BORDER_RADIUS = 18
BG_ALPHA = 242
ANIMATION_DURATION = 240

GLOBAL_HOTKEY = "ctrl+space"
VOICE_HOTKEY = "alt+v"
TTS_MAX_CHARS = 800

# ── Moonlit Nocturnal Jewel Palette ──────────────────────────────────────────
COLOR_BG_TOP = QColor(18, 15, 33, BG_ALPHA)       # #120F21 Deep Nocturnal Velvet
COLOR_BG_BOT = QColor(29, 22, 49, BG_ALPHA)       # #1D1631 Twilight Indigo
COLOR_BG = COLOR_BG_TOP
COLOR_GOLD = QColor(232, 197, 137, 225)           # #E8C589 Champagne Gold Filigree
COLOR_GOLD_SOFT = QColor(232, 197, 137, 95)
COLOR_BORDER = COLOR_GOLD
COLOR_TEXT = QColor(255, 248, 240)                # #FFF8F0 Warm Ivory (contrast >= 7:1)
COLOR_SAKURA = QColor(244, 184, 200)              # #F4B8C8 Soft Sakura Rose
COLOR_ACCENT = COLOR_SAKURA if THEME_MODE == "wibu" else QColor(147, 197, 253)
COLOR_THINKING = QColor(216, 200, 248)            # #D8C8F8 Starlight Lavender
COLOR_WAVE_START = COLOR_GOLD
COLOR_WAVE_END = COLOR_ACCENT

BRAND_TITLE = "✦ MOONLIT CHRONICLE" if THEME_MODE == "wibu" else "✦ SCHOLAR CHRONICLE"
PLACEHOLDER_TEXT = "  Gõ hoặc nói điều bạn muốn cùng phân tích..."

INPUT_BOX_QSS = f"""
    QLineEdit {{
        background-color: rgba(34, 27, 58, 205);
        color: rgb({COLOR_TEXT.red()}, {COLOR_TEXT.green()}, {COLOR_TEXT.blue()});
        border: 1px solid rgba(232, 197, 137, 115);
        border-radius: 12px;
        padding: 6px 14px;
        selection-background-color: rgba(244, 184, 200, 110);
    }}
    QLineEdit:focus {{
        border: 1.5px solid rgba(232, 197, 137, 235);
        background-color: rgba(42, 33, 70, 230);
    }}
    QLineEdit:disabled {{
        color: rgba(216, 200, 248, 150);
    }}
"""

SEND_BTN_QSS = """
    QPushButton {
        background-color: rgba(232, 197, 137, 45);
        color: #E8C589;
        border: 1px solid rgba(232, 197, 137, 165);
        border-radius: 12px;
        font-size: 15px;
        font-weight: bold;
    }
    QPushButton:hover {
        background-color: rgba(232, 197, 137, 90);
        color: #FFF8F0;
        border: 1.5px solid #E8C589;
    }
    QPushButton:pressed {
        background-color: rgba(244, 184, 200, 120);
    }
"""

RESULT_BOX_QSS = f"""
    QTextEdit {{
        background-color: rgba(20, 16, 36, 225);
        color: rgb({COLOR_TEXT.red()}, {COLOR_TEXT.green()}, {COLOR_TEXT.blue()});
        border: 1px solid rgba(232, 197, 137, 90);
        border-radius: 12px;
        padding: 12px 16px;
        line-height: 1.65;
    }}
    QScrollBar:vertical {{
        width: 5px;
        background: transparent;
    }}
    QScrollBar::handle:vertical {{
        background: rgba(232, 197, 137, 140);
        border-radius: 2px;
    }}
"""

FOOTER_BTN_QSS = """
    QPushButton {
        background-color: rgba(34, 27, 58, 175);
        color: #E8C589;
        border: 1px solid rgba(232, 197, 137, 95);
        border-radius: 8px;
        padding: 4px 10px;
        font-size: 11px;
    }
    QPushButton:hover {
        color: #FFF8F0;
        border-color: #E8C589;
        background-color: rgba(232, 197, 137, 45);
    }
"""

STATUS_LABEL_QSS = f"""
    QLabel {{
        color: rgba({COLOR_THINKING.red()}, {COLOR_THINKING.green()}, {COLOR_THINKING.blue()}, 230);
        padding: 2px 4px;
    }}
"""

__all__ = [
    "WINDOW_WIDTH", "WINDOW_HEIGHT_MIN", "WINDOW_HEIGHT_MAX", "BORDER_RADIUS",
    "BG_ALPHA", "ANIMATION_DURATION", "GLOBAL_HOTKEY", "VOICE_HOTKEY",
    "TTS_MAX_CHARS", "THEME_MODE", "TTS_VOICE", "TTS_RATE", "TTS_PITCH",
    "VOICE_PACK_ID", "PARTICLES_ENABLED", "COLOR_BG", "COLOR_BG_TOP", "COLOR_BG_BOT",
    "COLOR_GOLD", "COLOR_GOLD_SOFT", "COLOR_BORDER", "COLOR_TEXT", "COLOR_SAKURA",
    "COLOR_ACCENT", "COLOR_THINKING", "COLOR_WAVE_START", "COLOR_WAVE_END",
    "BRAND_TITLE", "PLACEHOLDER_TEXT", "INPUT_BOX_QSS", "SEND_BTN_QSS",
    "RESULT_BOX_QSS", "FOOTER_BTN_QSS", "STATUS_LABEL_QSS",
]
