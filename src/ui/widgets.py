"""
src/ui/widgets.py — Custom Moonlit Visual Novel PyQt6 Components (Zero AI-Slop).
Gồm: VoiceVisualizerWidget (silk harmonic ribbon), ModernMicButton, StatusHeaderWidget,
EngineBadgeBar, CharacterPortraitWidget (5 states + procedural starlight crest), ParticleOverlayWidget.
"""
import logging
import math
import os
import random
from pathlib import Path
from typing import Any, Dict, List, Optional

from PyQt6.QtCore import QPointF, QRectF, QTimer, Qt
from PyQt6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPixmap,
)
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from src.ui.styles import (
    BRAND_TITLE,
    COLOR_ACCENT,
    COLOR_GOLD,
    COLOR_GOLD_SOFT,
    COLOR_SAKURA,
    COLOR_THINKING,
    COLOR_WAVE_END,
    COLOR_WAVE_START,
    FOOTER_BTN_QSS,
    INPUT_BOX_QSS,
    PARTICLES_ENABLED,
    PLACEHOLDER_TEXT,
    RESULT_BOX_QSS,
    SEND_BTN_QSS,
    STATUS_LABEL_QSS,
    THEME_MODE,
    VOICE_PACK_ID,
)

logger = logging.getLogger("UIWidgets")

_ROOT_ASSETS = Path(__file__).resolve().parent.parent.parent / "assets" / "characters"


def paint_filigree_frame(painter: QPainter, rect: QRectF, radius: float = 18.0) -> None:
    """Vẽ khung Visual Novel kép mạ vàng champagne và hoa văn sao 4 cánh ở góc."""
    painter.setPen(QPen(COLOR_GOLD, 1.3))
    outer = QPainterPath()
    outer.addRoundedRect(rect, radius, radius)
    painter.drawPath(outer)

    inner_rect = rect.adjusted(4.5, 4.5, -4.5, -4.5)
    painter.setPen(QPen(COLOR_GOLD_SOFT, 0.9))
    inner = QPainterPath()
    inner.addRoundedRect(inner_rect, max(4.0, radius - 4.0), max(4.0, radius - 4.0))
    painter.drawPath(inner)

    for cx, cy in (
        (inner_rect.left() + 8, inner_rect.top() + 8),
        (inner_rect.right() - 8, inner_rect.top() + 8),
        (inner_rect.left() + 8, inner_rect.bottom() - 8),
        (inner_rect.right() - 8, inner_rect.bottom() - 8),
    ):
        star = _four_point_star(cx, cy, outer_r=4.2, inner_r=1.3)
        painter.fillPath(star, COLOR_GOLD)


def _four_point_star(cx: float, cy: float, outer_r: float, inner_r: float) -> QPainterPath:
    path = QPainterPath()
    pts: List[QPointF] = []
    for i in range(8):
        angle = i * math.pi / 4.0
        r = outer_r if i % 2 == 0 else inner_r
        pts.append(QPointF(cx + r * math.cos(angle), cy + r * math.sin(angle)))
    path.moveTo(pts[0])
    for p in pts[1:]:
        path.lineTo(p)
    path.closeSubpath()
    return path


class CharacterPortraitWidget(QWidget):
    """Khung chân dung Visual Novel theo 5 trạng thái (PNG tùy biến hoặc Starlight Crest)."""

    VALID_STATES = ("idle", "listening", "thinking", "speaking", "insight")

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        pack_id: str = VOICE_PACK_ID,
        assets_dir: Optional[Path] = None,
    ) -> None:
        super().__init__(parent)
        self.setFixedSize(48, 48)
        self._pack_id = pack_id
        self._assets_dir = Path(assets_dir) if assets_dir else _ROOT_ASSETS
        self._state: str = "idle"
        self._pixmaps: Dict[str, Optional[QPixmap]] = {}
        self._load_state_assets()

    @property
    def current_state(self) -> str:
        return self._state

    @property
    def has_custom_pixmap(self) -> bool:
        return self._pixmaps.get(self._state) is not None

    def _load_state_assets(self) -> None:
        char_dir = self._assets_dir / self._pack_id
        for st in self.VALID_STATES:
            img_path = char_dir / f"{st}.png"
            if img_path.is_file() and img_path.stat().st_size > 0:
                pm = QPixmap(str(img_path))
                self._pixmaps[st] = pm if not pm.isNull() else None
            else:
                self._pixmaps[st] = None

    def set_state(self, state: str) -> None:
        """Chuyển trạng thái biểu cảm nhân vật (`idle|listening|thinking|speaking|insight`; alias `caution`)."""
        norm = {"caution": "insight"}.get(state.strip().lower(), state.strip().lower())
        self._state = norm if norm in self.VALID_STATES else "idle"
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx, cy = self.width() / 2.0, self.height() / 2.0

        accent_map = {
            "idle": COLOR_GOLD,
            "listening": COLOR_SAKURA,
            "thinking": COLOR_THINKING,
            "speaking": QColor(147, 197, 253),
            "insight": QColor(250, 204, 21),
        }
        ring_color = accent_map.get(self._state, COLOR_GOLD)

        pm = self._pixmaps.get(self._state)
        if pm is not None:
            clip = QPainterPath()
            clip.addEllipse(QRectF(3, 3, self.width() - 6, self.height() - 6))
            painter.setClipPath(clip)
            painter.drawPixmap(3, 3, self.width() - 6, self.height() - 6, pm)
            painter.setClipping(False)
        else:
            painter.setBrush(QColor(28, 22, 48, 235))
            painter.setPen(QPen(ring_color, 1.5))
            painter.drawEllipse(QRectF(4, 4, self.width() - 8, self.height() - 8))
            painter.setPen(QPen(COLOR_GOLD_SOFT, 0.9))
            painter.drawEllipse(QRectF(8, 8, self.width() - 16, self.height() - 16))
            crest = _four_point_star(cx, cy, outer_r=11.0, inner_r=3.6)
            painter.fillPath(crest, ring_color)
        painter.end()


class ParticleOverlayWidget(QWidget):
    """Lớp hạt ánh sao / cánh hoa anh đào trang trí nhẹ ở 30 FPS (tự tắt khi ẩn)."""

    def __init__(self, parent: Optional[QWidget] = None, enabled: bool = PARTICLES_ENABLED) -> None:
        super().__init__(parent)
        self._enabled = enabled
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._particles = [
            {
                "x": random.uniform(20.0, 680.0),
                "y": random.uniform(10.0, 380.0),
                "r": random.uniform(1.2, 2.4),
                "vy": random.uniform(0.35, 0.85),
                "vx": random.uniform(-0.2, 0.25),
                "alpha": random.randint(45, 115),
            }
            for _ in range(14)
        ]
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._on_tick)

    def start_particles(self) -> None:
        """Khởi động bộ đếm hạt trang trí nếu công tắc được bật."""
        if self._enabled and not self._timer.isActive():
            self._timer.start()

    def stop_particles(self) -> None:
        """Dừng bộ đếm hoàn toàn để tiết kiệm 100% CPU khi cửa sổ ẩn."""
        if self._timer.isActive():
            self._timer.stop()

    def _on_tick(self) -> None:
        w = max(200, self.width())
        h = max(120, self.height())
        for p in self._particles:
            p["y"] += p["vy"]
            p["x"] += p["vx"]
            if p["y"] > h:
                p["y"] = 4.0
                p["x"] = random.uniform(16.0, float(w - 16))
            if p["x"] < 8 or p["x"] > w - 8:
                p["x"] = random.uniform(16.0, float(w - 16))
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        if not self._enabled:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        for p in self._particles:
            color = QColor(244, 184, 200, int(p["alpha"])) if p["r"] > 1.8 else QColor(232, 197, 137, int(p["alpha"]))
            painter.setBrush(color)
            painter.drawEllipse(QPointF(p["x"], p["y"]), p["r"], p["r"])
        painter.end()


class VoiceVisualizerWidget(QWidget):
    """Dải sóng lụa harmonic mượt mà khi thu/phát giọng nói (tự dừng timer khi ẩn)."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._is_active: bool = False
        self._num_bars: int = 9
        self._phases: List[float] = [i * 0.7 for i in range(self._num_bars)]
        self._speeds: List[float] = [0.16 + (i % 3) * 0.06 for i in range(self._num_bars)]
        self._amplitudes: List[float] = [0.45, 0.7, 0.9, 1.1, 1.2, 1.1, 0.9, 0.7, 0.45]
        self._energy_level: float = 0.4
        self.setFixedHeight(26)
        self.setMinimumWidth(180)
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._on_tick)
        self.hide()

    def set_audio_level(self, level: float) -> None:
        clamped = min(1.0, max(0.08, float(level)))
        self._energy_level = 0.5 * self._energy_level + 0.5 * clamped

    def set_active(self, active: bool) -> None:
        self._is_active = active
        if active:
            self._energy_level = 0.4
            self.show()
            self._timer.start()
        else:
            self._timer.stop()
            self.hide()
            self.update()

    def _on_tick(self) -> None:
        for i in range(self._num_bars):
            self._phases[i] += self._speeds[i] + random.uniform(-0.015, 0.015)
        self._energy_level = max(0.1, self._energy_level * 0.95)
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        if not self._is_active:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        bar_w, spacing = 4.0, 6.0
        total_w = self._num_bars * bar_w + (self._num_bars - 1) * spacing
        start_x = (w - total_w) / 2.0

        for i in range(self._num_bars):
            sin_f = 0.22 + 0.78 * abs(math.sin(self._phases[i]))
            factor = sin_f * (self._energy_level / 0.8)
            bar_h = max(3.0, min(float(h - 4.0), (h - 4.0) * factor * self._amplitudes[i]))
            x = start_x + i * (bar_w + spacing)
            y = (h - bar_h) / 2.0
            grad = QLinearGradient(x, y, x, y + bar_h)
            grad.setColorAt(0.0, COLOR_WAVE_START)
            grad.setColorAt(1.0, COLOR_WAVE_END)
            painter.setBrush(grad)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(QRectF(x, y, bar_w, bar_h), 2.0, 2.0)
        painter.end()


class ModernMicButton(QPushButton):
    """Nút Micro bo tròn phong cách Moonlit."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setFixedSize(40, 40)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._is_recording: bool = False
        self._apply_style()

    def set_recording(self, recording: bool) -> None:
        self._is_recording = recording
        self._apply_style()

    def _apply_style(self) -> None:
        if self._is_recording:
            self.setText("⏹")
            self.setToolTip("Dừng thu âm & Gửi phân tích (Alt+V)")
            self.setStyleSheet(
                "QPushButton { background-color: rgba(225, 83, 114, 225); color: #FFF8F0; "
                "border: 1.5px solid #F4B8C8; border-radius: 12px; font-size: 15px; font-weight: bold; }"
            )
        elif THEME_MODE == "wibu":
            self.setText("🌸")
            self.setToolTip("Nói chuyện cùng em nhé (Alt+V)")
            self.setStyleSheet(
                "QPushButton { background-color: rgba(34, 27, 58, 210); color: #F4B8C8; "
                "border: 1px solid rgba(232, 197, 137, 140); border-radius: 12px; font-size: 16px; }"
                "QPushButton:hover { border: 1.5px solid #E8C589; background-color: rgba(244, 184, 200, 40); }"
            )
        else:
            self.setText("🎙️")
            self.setToolTip("Bật Micro nói chuyện (Alt+V)")
            self.setStyleSheet(
                "QPushButton { background-color: rgba(34, 27, 58, 210); color: #E8C589; "
                "border: 1px solid rgba(232, 197, 137, 140); border-radius: 12px; font-size: 16px; }"
            )


class StatusHeaderWidget(QWidget):
    """Thanh Nameplate tiêu đề & trạng thái biểu cảm chuẩn Visual Novel."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(30)
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 0, 6, 0)
        layout.setSpacing(8)
        self.brand_label = QLabel(BRAND_TITLE, self)
        self.brand_label.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        self.brand_label.setStyleSheet("color: #E8C589; letter-spacing: 1.2px;")
        layout.addWidget(self.brand_label)
        layout.addStretch()
        self.status_badge = QLabel("✦ SẴN SÀNG", self)
        self.status_badge.setFont(QFont("Segoe UI", 8, QFont.Weight.DemiBold))
        layout.addWidget(self.status_badge)
        self.set_status("ready")

    def set_status(self, state: str, custom_text: str = "") -> None:
        styles = {
            "ready": (
                custom_text or "✦ SẴN SÀNG ĐỒNG HÀNH",
                "color: #E8C589; background: rgba(232, 197, 137, 0.14); border: 1px solid rgba(232, 197, 137, 0.45);",
            ),
            "recording": (
                custom_text or "❀ ĐANG NGHE CHÚ TÂM...",
                "color: #F4B8C8; background: rgba(244, 184, 200, 0.18); border: 1px solid rgba(244, 184, 200, 0.65);",
            ),
            "transcribing": (
                custom_text or "✦ ĐANG LẮNG ĐỌNG LỜI NÓI...",
                "color: #FCD34D; background: rgba(252, 211, 77, 0.15); border: 1px solid rgba(252, 211, 77, 0.55);",
            ),
            "thinking": (
                custom_text or "☾ ĐANG SUY LUẬN & ĐỐI CHIẾU...",
                "color: #D8C8F8; background: rgba(216, 200, 248, 0.16); border: 1px solid rgba(216, 200, 248, 0.55);",
            ),
            "speaking": (
                custom_text or "✦ ĐANG CẤT LỜI...",
                "color: #93C5FD; background: rgba(147, 197, 253, 0.16); border: 1px solid rgba(147, 197, 253, 0.55);",
            ),
            "insight": (
                custom_text or "✦ PHÁT HIỆN ĐIỂM ĐÁNG CHÚ Ý",
                "color: #E8C589; background: rgba(232, 197, 137, 0.22); border: 1px solid #E8C589;",
            ),
        }
        text, css = styles.get(state, (custom_text or state.upper(), "color: #E8C589;"))
        self.status_badge.setText(text)
        self.status_badge.setStyleSheet(f"QLabel {{ {css} border-radius: 8px; padding: 2px 9px; }}")


class EngineBadgeBar(QWidget):
    """Thanh huy hiệu nguồn gốc câu trả lời (Zero AI-Slop Chronicle Tags)."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(26)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.chip_label = QLabel(self)
        self.chip_label.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        layout.addWidget(self.chip_label)
        layout.addStretch()
        self.hide()

    def set_engine(self, engine_type: str) -> None:
        badges = {
            "desktop": ("✦ THAO TÁC TỨC THÌ", "color: #93C5FD; background: rgba(147, 197, 253, 0.14); border: 1px solid rgba(147, 197, 253, 0.45);"),
            "rag": ("✦ KHO TRI THỨC HỌC THUẬT", "color: #F4B8C8; background: rgba(244, 184, 200, 0.14); border: 1px solid rgba(244, 184, 200, 0.5);"),
            "socratic": ("✦ ĐỒNG PHÂN TÍCH SOCRATIC", "color: #E8C589; background: rgba(232, 197, 137, 0.16); border: 1px solid rgba(232, 197, 137, 0.55);"),
            "web": ("✦ KHÁM PHÁ TRI THỨC MỞ", "color: #FCD34D; background: rgba(252, 211, 77, 0.14); border: 1px solid rgba(252, 211, 77, 0.5);"),
            "direct": ("✦ ĐỐI THOẠI TRỰC TIẾP", "color: #D8C8F8; background: rgba(216, 200, 248, 0.14); border: 1px solid rgba(216, 200, 248, 0.5);"),
        }
        text, css = badges.get(
            engine_type.lower(),
            ("✦ PHẢN HỒI HỌC THUẬT", "color: #E8C589; background: rgba(232, 197, 137, 0.12); border: 1px solid #E8C589;"),
        )
        self.chip_label.setText(text)
        self.chip_label.setStyleSheet(f"QLabel {{ {css} border-radius: 6px; padding: 2px 9px; letter-spacing: 0.6px; }}")
        self.show()

    def clear(self) -> None:
        self.hide()


def build_spotlight_layout(win: Any, particles_enabled: bool = PARTICLES_ENABLED) -> None:
    """Dựng toàn bộ layout widget con cho SpotlightWindow theo phong cách Moonlit Visual Novel."""
    win.particles = ParticleOverlayWidget(win, enabled=particles_enabled)
    win.particles.lower()

    layout = QVBoxLayout(win)
    layout.setContentsMargins(18, 14, 18, 14)
    layout.setSpacing(6)

    win.header = StatusHeaderWidget(win)
    layout.addWidget(win.header)

    input_row = QHBoxLayout()
    input_row.setSpacing(8)
    win.portrait = CharacterPortraitWidget(win)
    input_row.addWidget(win.portrait)

    win.mic_btn = ModernMicButton(win)
    win.mic_btn.clicked.connect(win.toggle_voice_recording)
    input_row.addWidget(win.mic_btn)

    win.input_box = QLineEdit(win)
    win.input_box.setPlaceholderText(PLACEHOLDER_TEXT)
    win.input_box.setFont(QFont("Segoe UI", 12))
    win.input_box.setMinimumHeight(40)
    win.input_box.setStyleSheet(INPUT_BOX_QSS)
    win.input_box.returnPressed.connect(win._on_submit)
    win.input_box.textChanged.connect(win._on_input_text_changed)
    input_row.addWidget(win.input_box, 1)

    win.send_btn = QPushButton("➤", win)
    win.send_btn.setFixedSize(40, 40)
    win.send_btn.setCursor(Qt.CursorShape.PointingHandCursor)
    win.send_btn.setToolTip("Gửi yêu cầu (Enter)")
    win.send_btn.setStyleSheet(SEND_BTN_QSS)
    win.send_btn.clicked.connect(win._on_submit)
    input_row.addWidget(win.send_btn)
    layout.addLayout(input_row)

    win.visualizer = VoiceVisualizerWidget(win)
    layout.addWidget(win.visualizer)
    win.engine_badge = EngineBadgeBar(win)
    layout.addWidget(win.engine_badge)
    win.status_label = QLabel("   Đang suy nghĩ...", win)
    win.status_label.setFont(QFont("Segoe UI", 10))
    win.status_label.setStyleSheet(STATUS_LABEL_QSS)
    win.status_label.hide()
    layout.addWidget(win.status_label)

    win.result_box = QTextEdit(win)
    win.result_box.setReadOnly(True)
    win.result_box.setFont(QFont("Segoe UI", 11))
    win.result_box.setMinimumHeight(140)
    win.result_box.setMaximumHeight(260)
    win.result_box.setStyleSheet(RESULT_BOX_QSS)
    win.result_box.hide()
    layout.addWidget(win.result_box)

    win.footer_bar = QWidget(win)
    fl = QHBoxLayout(win.footer_bar)
    fl.setContentsMargins(2, 2, 2, 2)
    fl.setSpacing(8)
    win.tts_toggle_btn = QPushButton("🔊 Đọc lại", win.footer_bar)
    win.tts_toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
    win.tts_toggle_btn.setStyleSheet(FOOTER_BTN_QSS)
    win.tts_toggle_btn.clicked.connect(win._toggle_tts_replay)
    fl.addWidget(win.tts_toggle_btn)

    win.copy_btn = QPushButton("📋 Sao chép", win.footer_bar)
    win.copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
    win.copy_btn.setStyleSheet(FOOTER_BTN_QSS)
    win.copy_btn.clicked.connect(win._copy_response)
    fl.addWidget(win.copy_btn)
    fl.addStretch()
    hint = QLabel("Ctrl+Space: Ẩn/Hiện  |  Alt+V: Mic  |  Esc: Đóng", win.footer_bar)
    hint.setStyleSheet("color: #64748b; font-size: 11px;")
    fl.addWidget(hint)
    win.footer_bar.hide()
    layout.addWidget(win.footer_bar)
