---
name: scholar-anime-ui
description: >-
  Radiant, handcrafted Anime & Visual Novel PyQt6 visual design for Digital
  Scholar (agent_nckh), strictly eliminating generic AI/chatbot UI clichés.
  Use when designing or restyling visual layouts, color palettes, QPainter
  filigree borders, sakura/starlight particles, character portrait stages,
  harmonic audio ribbons, Voice Studio panels, or purging sterile AI SaaS
  widgets in src/ui/styles.py, src/ui/widgets.py, or tools/voice_studio.py.
  Do NOT use alone for QThread concurrency or hotkey debugging — pair with
  scholar-pyqt-threading whenever touching signals or worker threads.
  Trigger phrases: "anime UI", "UI lộng lẫy", "visual novel UI", "bỏ UI AI",
  "restyle spotlight", "character portrait", "sakura particles", "filigree",
  "giao diện anime", "voice studio UI", "đẹp lung linh".
---

# Digital Scholar Anime UI Craft (Anti-AI-Slop Edition)

> **Scope Boundary**: This skill governs **visual art direction, QPainter craft, typography, and Anti-AI-Slop copywriting**. Whenever a visual edit also touches `QThread`, `pyqtSignal`, or `QMediaPlayer`, pair it with `scholar-pyqt-threading`.

## Iron Laws

1. **ZERO "AI UI" CLICHÉS**: Never ship generic chatbot/SaaS aesthetics. Explicitly banned:
   - Generic AI emojis (`🤖`, `🧠`, `✨`, `⚡`, `💬`, `🔍`) as UI chrome — draw crisp vector `QPainterPath` emblems (4-point starlight, crest diamond, crescent, petal, quill) instead.
   - Technical jargon exposed on user-facing chrome (`HYBRID RAG`, `SILERO VAD`, `GEMINI LIVE`, `AI RESPONSE`, `DUCKDUCKGO`). Replace with diegetic anime/grimoire terminology (see [references/anti-ai-slop-checklist.md](./references/anti-ai-slop-checklist.md)).
   - Flat gray/violet SaaS rounded cards, generic purple-to-cyan buttons, or plain vertical admin forms.
2. **ANIME / VISUAL NOVEL / JRPG ART DIRECTION**: Every window must feel like a handcrafted companion stage inspired by *Honkai: Star Rail*, *Genshin Impact*, *Blue Archive*, and *The Angel Next Door (Mahiru)*:
   - **Layered Nocturnal Jewel Canvas**: Deep eye-safe midnight base (`#120F21` -> `#1D1631`, contrast >= 7:1) so warm champagne gold (`#E8C589`), sakura rose (`#F7A8C8`), and moonlight ivory (`#FFF8F0`) accents truly *glow* without blinding the user.
   - **Double Filigree Frame + Starlight Corners**: Outer warm-gold hairline + inner frosted-pearl inset hairline + 4-point celestial diamond ornaments painted via `QPainterPath`.
   - **Character Presence First**: Dedicated character bust/portrait medallion with soft rim-light halo, subtle breathing motion (`QPropertyAnimation`), and reactive expression states (`idle`, `listening`, `contemplating`, `speaking`).
   - **Living Atmosphere (0% CPU when hidden)**: Soft drifting sakura petals / golden stardust rendered in `QPainter` at 30 FPS (`QTimer(33)`), **strictly stopped in `hideEvent()`** so hidden HUD uses `0.0%` CPU.
3. **ARCHITECTURAL & PERFORMANCE SAFETY (Intel Arc iGPU / 16 GB RAM)**:
   - Obey `A001` (no `time.sleep`) and `A002` (no `QtWidgets` in workers).
   - **Never** attach real-time `QGraphicsBlurEffect` to animated containers (causes severe compositor stutter on Intel iGPU). Bake soft radial glows once into offscreen `QPixmap` caches instead.
   - **Never** bloat `src/ui/spotlight.py` (1,233-line `GodFile`). Place ornate components in `src/ui/widgets.py` (or `src/ui/anime/`) and tokens in `src/ui/styles.py`.

## Visual Craft Playbook

1. Load color tokens, typography pairing, and `QPainter` recipes from [references/anime-design-tokens.md](./references/anime-design-tokens.md).
2. Audit every label, icon, badge, and placeholder against [references/anti-ai-slop-checklist.md](./references/anti-ai-slop-checklist.md) BEFORE editing code.
3. Paint visual layers cleanly from back to front:
   - Layer 0: Nocturnal radial-aurora canvas + optional character silhouette wash (opacity <= 18% behind text).
   - Layer 1: Ambient drifting petals/stardust (`12–18` particles, `QTimer(33)`, auto-paused on `hideEvent()`).
   - Layer 2: Double filigree border + celestial corner diamonds (`QPainterPath`).
   - Layer 3: Character nameplate ribbon + portrait medallion + diegetic mode crest.
   - Layer 4: Visual Novel dialogue area (warm ivory `#FFF8F0` text, generous line height) + ornate input bar + harmonic silk audio ribbon.
4. Keep every new widget headlessly testable in `tests/test_ui_widgets.py` (update assertions if UI labels change!).

## Deterministic Visual & Anti-Slop Verification Gate

After editing any PyQt6 UI file, run the automated AI-slop linter + render a 2×2 multi-state contact sheet (`ready / recording / thinking / speaking`) and inspect the PNG visually:

```powershell
.\venv\Scripts\python.exe .agents\skills\scholar-anime-ui\scripts\render_ui_preview.py --lint-slop --states --out ui_states_preview.png
.\venv\Scripts\python.exe -m unittest tests.test_ui_widgets tests.test_tier_a -v
```
