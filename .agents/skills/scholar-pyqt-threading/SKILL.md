---
name: scholar-pyqt-threading
description: >-
  PyQt6 concurrency, QThread worker lifecycles, global hotkeys, QMediaPlayer
  audio queuing, and cross-thread pyqtSignal/Slot safety for Digital Scholar
  (agent_nckh). Use when modifying src/ui/workers.py, QThread wiring or media
  playback in src/ui/spotlight.py, tray.py, or debugging UI freezes, C++
  RuntimeError crashes, or hotkey glitches. Do NOT use for visual aesthetics,
  color palettes, QPainter art, or anime restyling — use scholar-anime-ui for
  those (combine both when building animated widgets).
  Trigger phrases: "QThread", "pyqtSignal", "UI freeze", "RuntimeError wrapped C++",
  "hotkey", "QMediaPlayer", "worker lifecycle", "spotlight crash", "signal contract".
---

# Digital Scholar PyQt6 & Threading Guard

> **Scope Boundary**: This skill governs **threading, signals, hotkeys, and Qt C++ memory safety**. For visual craft, palettes, QPainter filigree/particles, and removing AI-slop UI tropes, also activate `scholar-anime-ui`.

## Iron Laws (Tier A — Crash / Freeze Prevention)

1. **MAIN THREAD IS SACRED (`A001`)**: Zero `time.sleep()`, zero blocking file/network I/O, zero STT/TTS synthesis inside `SpotlightWindow`, `widgets.py`, `tray.py`, or `main.py`. Use `QTimer.singleShot()` for delays and `QThread` workers for work.
2. **WORKER UI ISOLATION (`A002`)**: `src/ui/workers.py` must NEVER import `QtWidgets` (`QWidget`, `QMainWindow`, `QApplication`, `QDialog`) or mutate UI widgets directly. Emit `pyqtSignal` only.
3. **NEW EVENT LOOP PER WORKER**: Any `QThread` using `async/await` (`TTSWorker`, `VoiceWorker`) must create and close its own loop:
   ```python
   loop = asyncio.new_event_loop()
   asyncio.set_event_loop(loop)
   try:
       ...
   finally:
       loop.close()
   ```
   Never call `asyncio.get_event_loop()` inside a worker thread.
4. **ANTI-RUNTIMEERROR LIFECYCLE**: Clear the Python ref BEFORE `deleteLater`, and wrap every `.isRunning()` / `.emit()` in `try ... except RuntimeError`:
   ```python
   worker.finished.connect(lambda: setattr(self, "_worker", None))
   worker.finished.connect(worker.deleteLater)
   ```
5. **GRACEFUL SHUTDOWN SEQUENCE**: Always `worker.stop()` -> `worker.wait(3000)` -> `if worker.isRunning(): worker.terminate()`. Never leave zombie threads.
6. **AST NAMING CONVENTIONS (`C001`–`C003`)**: `QThread`/`QRunnable` classes end in `*Worker` (`C001`), `pyqtSignal` starts with `sig_*` (`C002`), `@pyqtSlot` handlers start with `_on_*` (`C003`).

## Anti-Regression Signal Trace Protocol

Before modifying ANY signal, slot, or worker payload:
1. Open [references/signal-catalog.md](./references/signal-catalog.md) to verify every emitter and receiver.
2. If changing a signal argument type or arity, update **every connected slot** and **disconnect/reconnect block** in `src/ui/spotlight.py` in the same edit, then update `references/signal-catalog.md`.
3. Wrap every `.emit()` inside worker threads in `try ... except RuntimeError: break/pass`.

## Global Hotkey & Media Queue Rules

- `GLOBAL_HOTKEY = "ctrl+space"` uses `trigger_on_release=True` to avoid Windows key-repeat double-toggle.
- Voice hotkeys support `alt+v`, `alt+space`, `ctrl+shift+space` (VAD toggle) and `alt+v` / `alt+space` hold-to-talk (PTT).
- Windows global hooks require Administrator privileges; log clearly if hook registration fails without crashing the UI.
- Always stop the previous `TTSWorker` and clear pending audio queue before starting a new response to prevent overlapping voices.

## Verification

```powershell
.\venv\Scripts\python.exe -m unittest tests.test_ui_widgets tests.test_tier_a tests.test_tier_c -v
.\venv\Scripts\python.exe .agents\skills\scholar-architect\scripts\check_arch.py
```
