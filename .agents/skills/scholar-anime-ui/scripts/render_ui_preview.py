#!/usr/bin/env python3
"""
Offscreen PyQt6 UI Preview Renderer & Anti-AI-Slop Linter for Digital Scholar.
"""
import argparse
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8")

from PyQt6.QtCore import QRectF, Qt  # noqa: E402
from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QApplication,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from src.ui.styles import (  # noqa: E402
    COLOR_BG_BOT,
    COLOR_BG_TOP,
    INPUT_BOX_QSS,
    PLACEHOLDER_TEXT,
    RESULT_BOX_QSS,
    WINDOW_WIDTH,
)
from src.ui.widgets import (  # noqa: E402
    CharacterPortraitWidget,
    EngineBadgeBar,
    ModernMicButton,
    StatusHeaderWidget,
    VoiceVisualizerWidget,
    paint_filigree_frame,
)

BANNED_SLOP_TOKENS = [
    "🤖", "🧠", "⚡", "💬", "🔍",
    "AI RESPONSE", "HYBRID RAG", "SILERO VAD", "GEMINI LIVE", "DUCKDUCKGO",
]


def run_slop_lint() -> int:
    targets = [
        os.path.join(ROOT_DIR, "src", "ui", "styles.py"),
        os.path.join(ROOT_DIR, "src", "ui", "widgets.py"),
    ]
    hits = 0
    print("=== ANTI-AI-SLOP UI AUDIT ===")
    for fpath in targets:
        if not os.path.isfile(fpath):
            continue
        rel = os.path.relpath(fpath, ROOT_DIR)
        with open(fpath, encoding="utf-8") as f:
            for lineno, line in enumerate(f, 1):
                stripped = line.strip()
                if stripped.startswith("#") or stripped.startswith('"""'):
                    continue
                for tok in BANNED_SLOP_TOKENS:
                    if tok in line:
                        print(f"  [SLOP] {rel}:{lineno} contains '{tok}' -> {stripped[:80]}")
                        hits += 1
    print(f"  Total AI-slop hits: {hits}")
    return hits


class StateCard(QWidget):
    def __init__(self, state: str, portrait_state: str, engine: str, recording: bool = False) -> None:
        super().__init__()
        self.setFixedSize(WINDOW_WIDTH, 260)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(8)

        header = StatusHeaderWidget(self)
        header.set_status(state)
        layout.addWidget(header)

        row = QHBoxLayout()
        portrait = CharacterPortraitWidget(self)
        portrait.set_state(portrait_state)
        row.addWidget(portrait)

        inp = QLineEdit(self)
        inp.setPlaceholderText(PLACEHOLDER_TEXT)
        inp.setStyleSheet(INPUT_BOX_QSS)
        inp.setFixedHeight(38)
        row.addWidget(inp)

        mic = ModernMicButton(self)
        mic.set_recording(recording)
        row.addWidget(mic)
        layout.addLayout(row)

        viz = VoiceVisualizerWidget(self)
        viz.set_active(recording or state == "speaking")
        viz.set_audio_level(0.78 if recording else 0.55)
        layout.addWidget(viz)

        badge = EngineBadgeBar(self)
        badge.set_engine(engine)
        layout.addWidget(badge)

        res = QTextEdit(self)
        res.setStyleSheet(RESULT_BOX_QSS)
        res.setReadOnly(True)
        res.setPlainText(
            f"Moonlit State: {state} ({portrait_state}) | Chronicle Source: {engine}\n"
            "Phương pháp này sử dụng EvidenceSpan gắn kèm số trang PDF gốc."
        )
        layout.addWidget(res)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(2.0, 2.0, float(self.width() - 4), float(self.height() - 4))
        path = QPainterPath()
        path.addRoundedRect(rect, 18.0, 18.0)
        grad = QLinearGradient(0, 0, 0, self.height())
        grad.setColorAt(0.0, COLOR_BG_TOP)
        grad.setColorAt(1.0, COLOR_BG_BOT)
        p.fillPath(path, grad)
        paint_filigree_frame(p, rect, radius=18.0)
        p.end()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="ui_preview.png", help="Output PNG path")
    parser.add_argument("--states", action="store_true", help="Render multi-state Moonlit contact sheet")
    parser.add_argument("--lint-slop", action="store_true", help="Scan UI files for generic AI-slop tokens")
    parser.add_argument("--strict-slop", action="store_true", help="Return exit code 1 if any AI-slop hit is found")
    args = parser.parse_args()

    slop_hits = run_slop_lint() if (args.lint_slop or args.strict_slop) else 0
    app = QApplication.instance() or QApplication(sys.argv)

    if args.states:
        root = QWidget()
        root.setStyleSheet("background-color: #090712;")
        grid = QGridLayout(root)
        grid.setContentsMargins(16, 16, 16, 16)
        grid.setSpacing(14)
        grid.addWidget(StateCard("ready", "idle", "direct", False), 0, 0)
        grid.addWidget(StateCard("recording", "listening", "desktop", True), 0, 1)
        grid.addWidget(StateCard("thinking", "thinking", "rag", False), 1, 0)
        grid.addWidget(StateCard("speaking", "speaking", "socratic", False), 1, 1)
        grid.addWidget(StateCard("insight", "insight", "socratic", False), 2, 0)
        root.adjustSize()
        canvas = root
    else:
        canvas = StateCard("thinking", "thinking", "rag", False)

    canvas.show()
    app.processEvents()
    out_path = os.path.abspath(args.out)
    ok = canvas.grab().save(out_path, "PNG")
    canvas.close()
    if not ok:
        print(f"[ERROR] Failed to save preview to {out_path}")
        return 1
    print(f"[OK] Saved offscreen UI preview: {out_path}")
    return 1 if (args.strict_slop and slop_hits > 0) else 0


if __name__ == "__main__":
    sys.exit(main())
