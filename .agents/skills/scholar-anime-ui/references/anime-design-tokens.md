# Anime & Visual Novel PyQt6 Design Tokens

## 1. Signature Palettes (Eye-Safe Nocturnal + Radiant Jewel Accents)

### Theme A — *Moonlit Mahiru* (Champagne Gold × Sakura Pearl × Starlight Velvet) — Recommended Default
| Role | Hex / RGBA | Usage |
| :--- | :--- | :--- |
| `CANVAS_TOP` | `#120F21` (`rgba(18, 15, 33, 242)`) | Top of nocturnal velvet backdrop |
| `CANVAS_BOTTOM` | `#1D1631` (`rgba(29, 22, 49, 246)`) | Bottom depth gradient |
| `AURORA_GLOW_1` | `rgba(247, 168, 200, 42)` | Soft sakura halo behind portrait |
| `AURORA_GLOW_2` | `rgba(232, 197, 137, 34)` | Warm flaxen-gold corner bloom |
| `FILIGREE_GOLD` | `#E8C589` (`rgba(232, 197, 137, 210)`) | Primary hairline border, corner diamonds, nameplate trim |
| `FILIGREE_INNER` | `rgba(255, 244, 232, 48)` | Secondary inset glass highlight (2px inside outer frame) |
| `SAKURA_ACCENT` | `#F7A8C8` | Interactive focus glow, active crest, blossom highlights |
| `STARLIGHT_CYAN` | `#A5E3FF` | Harmonic audio ribbon peak & subtle celestial glint |
| `TEXT_PRIMARY` | `#FFF8F0` | Main dialogue body (warm ivory — zero harsh blue glare) |
| `TEXT_SECONDARY` | `#D7C7DC` | Captions, timestamps, subtle status poetry |
| `SURFACE_GLASS` | `rgba(30, 23, 48, 195)` | Input bar & dialogue parchment glass fill |

### Theme B — *Astral Grimoire* (Deep Sapphire × Starlight Gold × Frost Lilac)
- Canvas: `#0B1022` -> `#141D38` | Gold: `#F2D28B` | Accent: `#93C5FD` | Text: `#F4F7FF`.

---

## 2. Typography Pairing (Windows 11 Safe)
- **Character Nameplate / Crest Title**: `"Georgia"` (or `"Palatino Linotype"` / bundled `"Cormorant Garamond"`), Bold, `letter-spacing: 1.4px`, color `#F5D9A4`.
- **Dialogue & Academic Body**: `"Segoe UI Variable Text"` / `"Segoe UI"`, `10.5pt`–`11pt`, line-height `1.65`, color `#FFF8F0`.
- **Code / Citations inside Dialogue**: `"Cascadia Code"` / `"Consolas"`, soft tinted pill `rgba(232, 197, 137, 24)` with `#F6DEB5` text.

---

## 3. Handcrafted `QPainter` Recipes (Zero External Dependencies)

### A. 4-Point Celestial Star Diamond (`QPainterPath`)
Draw at corners and nameplate dividers instead of Unicode `✨`:
```python
def draw_starlight_diamond(painter: QPainter, cx: float, cy: float, r: float, color: QColor) -> None:
    path = QPainterPath()
    inner = r * 0.28
    pts = [
        (cx, cy - r), (cx + inner, cy - inner),
        (cx + r, cy), (cx + inner, cy + inner),
        (cx, cy + r), (cx - inner, cy + inner),
        (cx - r, cy), (cx - inner, cy - inner),
    ]
    path.moveTo(*pts[0])
    for x, y in pts[1:]:
        path.lineTo(x, y)
    path.closeSubpath()
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)
    painter.drawPath(path)
```

### B. Double Filigree Visual Novel Frame
1. Paint rounded outer background (`border_radius = 18`) with vertical `QLinearGradient(CANVAS_TOP -> CANVAS_BOTTOM)`.
2. Paint 2 pre-baked radial glows (`QRadialGradient`) in top-left and bottom-right corners.
3. Stroke outer border `1.2px` with `QLinearGradient` (`#E8C589` -> `#F7A8C8` -> `#E8C589`).
4. Stroke inset border (`rect.adjusted(4, 4, -4, -4)`) `0.8px` with `FILIGREE_INNER`.
5. Stamp 4 subtle corner filigree brackets + `draw_starlight_diamond` at top corners.

### C. Lightweight Ambient Sakura / Stardust Layer
- Keep particle count modest (`12–18` particles total) for < 1% CPU on Intel Core Ultra 7 155H.
- Each particle stores `(x, y, vx, vy, size, angle, spin, alpha, kind)`.
- Drive with `QTimer(33)` (30 FPS). **MANDATORY**: call `self._timer.stop()` in `hideEvent()` and `self._timer.start()` in `showEvent()`.

### D. Harmonic Voice Ribbon (Anime Replacement for Generic Equalizer)
- Instead of blocky rectangular bars, paint 2–3 layered translucent sine-wave silk ribbons (`QPainterPath` with cubic Bezier / smooth polyline) transitioning `#F7A8C8` -> `#E8C589` -> `#A5E3FF`, whose amplitude breathes smoothly with `set_audio_level(float)`.
