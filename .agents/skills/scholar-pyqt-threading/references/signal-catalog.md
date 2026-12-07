# PyQt6 Signal & Slot Contract Catalog (V7.0)

> **Anti-Regression Rule**: Never alter a signal's parameter types or order without updating all listed receivers below.

## 1. `AIWorker` (`src/ui/workers.py`) -> `SpotlightWindow` (`src/ui/spotlight.py`)

| Signal | Payload | Connected Slot(s) | Purpose |
| :--- | :--- | :--- | :--- |
| `sig_chunk` | `(str)` | `_on_ai_chunk(chunk)` | Stream delta text into Spotlight result box |
| `sig_sentence` | `(str)` | `_on_ai_sentence(sentence)` | Push complete sentence to `TTSController.enqueue_sentence()` (sanitized before speech) |
| `sig_engine` | `(str)` | `_on_ai_engine(engine_type)` | Update `EngineBadgeBar` (`rag`, `socratic`, `web`, `desktop`, `direct`) |
| `sig_finished` | `(str)` | `_on_ai_finished(answer)` | Finalize UI state, flush TTS input queue, store last response, return portrait to `idle` |
| `sig_error` | `(str)` | `_on_ai_error(error_msg)` | Display user-safe error banner and unlock busy state |

## 2. `TTSWorker` (`src/ui/workers.py`) & `TTSController` (`src/ui/tts_controller.py`)

| Component & Signal | Payload | Connected Slot(s) | Purpose |
| :--- | :--- | :--- | :--- |
| `TTSWorker.sig_chunk_ready` | `(str)` | `TTSController._on_tts_chunk_ready(path)` | Enqueue synthesized audio file path for sequential `QMediaPlayer` playback |
| `TTSWorker.sig_done` | `()` | *(disconnected/reconnected on restart)* | Notify that all queued sentences have been synthesized |
| `TTSController.sig_playback_started` | `()` | `SpotlightWindow._on_tts_started` | Switch `CharacterPortraitWidget` state to `speaking` |
| `TTSController.sig_playback_finished` | `()` | `SpotlightWindow._on_tts_finished` | Return `CharacterPortraitWidget` state to `idle` |

- Playback status hook: `QMediaPlayer.mediaStatusChanged` -> `TTSController._on_tts_status_changed(status)` (pops next audio chunk and removes played temp WAV/MP3).
- Greeting audio hook: Greeting `QMediaPlayer` -> `_on_greeting_status(status)` (for pre-recorded `assets/greeting_wibu.mp3` — non-blocking on mic start).

## 3. `VoiceWorker` (`src/ui/workers.py`) & `VoiceController` (`src/ui/voice_controller.py`)

| Component & Signal | Payload | Connected Slot(s) | Purpose |
| :--- | :--- | :--- | :--- |
| `VoiceWorker.sig_finished` | `(str)` | `VoiceController._on_voice_finished(text)` | Deliver final Gemini STT transcript |
| `VoiceController.sig_recording_started` | `()` | `SpotlightWindow._on_voice_recording_started()` | Activate mic UI, `CharacterPortraitWidget("listening")`, start visualizer |
| `VoiceController.sig_transcribing_started` | `()` | `SpotlightWindow._on_voice_transcribing_started()` | Switch to `thinking` state while STT finalizes |
| `VoiceController.sig_transcript_ready` | `(str)` | `SpotlightWindow._on_transcript_ready(text)` | Populate input box with `origin="user_voice"` and auto-submit |
| `VoiceController.sig_audio_empty` | `()` | `SpotlightWindow._on_voice_audio_empty()` | Reset UI cleanly when mic captured silence only |
| `VoiceController.sig_audio_level` | `(float)` | `SpotlightWindow.sig_audio_level` | Forward RMS energy from `VoiceRecorder` |
| `VoiceController.sig_vad_stopped` | `()` | `SpotlightWindow.sig_vad_stopped` | Marshal Silero VAD trailing-silence stop event to UI thread |

## 4. `GlobalHotkeyWorker` (`src/ui/workers.py`) -> `SpotlightWindow` / `main.py`

| Signal | Payload | Connected Slot(s) | Purpose |
| :--- | :--- | :--- | :--- |
| `sig_toggle` | `()` | `window.toggle_visibility` | Show/hide Spotlight HUD (`Ctrl+Space`, `trigger_on_release=True`) |
| `sig_voice` | `()` | `window.toggle_voice_recording` | Toggle Hands-free VAD recording (`Alt+V`, `Alt+Space`, `Ctrl+Shift+Space`) |
| `sig_ptt_start` | `()` | `window._on_ptt_start()` | Begin Push-to-Talk capture (`VOICE_MODE=ptt`) |
| `sig_ptt_stop` | `()` | `window._on_ptt_stop()` | End Push-to-Talk capture and submit audio to STT |

## 5. Internal Thread-Bridge Signals on `SpotlightWindow` (`src/ui/spotlight.py`)

| Signal | Payload | Connected Slot(s) | Purpose |
| :--- | :--- | :--- | :--- |
| `sig_vad_stopped` | `()` | `SpotlightWindow._on_vad_stop()` | Safely marshal Silero VAD trailing-silence callback from PyAudio thread to Main Thread |
| `sig_audio_level` | `(float)` | `SpotlightWindow._on_audio_level_received(lvl)` | Marshal RMS energy (`0.08..1.0`) from `VoiceRecorder.on_level` to `VoiceVisualizerWidget` |

## 6. Custom Moonlit Visual Novel UI Widgets (`src/ui/widgets.py`)

- `CharacterPortraitWidget`: Loads optional `assets/characters/<pack>/<state>.png` or renders champagne-gold 4-point starlight crest rings for 5 canonical states (`idle`, `listening`, `thinking`, `speaking`, `insight`; `"caution"` maps safely to `"insight"`). Connected directly to `TTSController.sig_playback_started` (`speaking`) and `TTSController.sig_playback_finished` (`idle`).
- `ParticleOverlayWidget`: Ambient sakura & gold-sparkle backdrop governed by `PARTICLES_ENABLED`; pauses `QTimer` automatically inside `hideEvent()` (0% background CPU).
- `VoiceVisualizerWidget`: 7-bar champagne/lavender harmonic ribbon driven by `set_audio_level(float)` and `set_active(bool)`.
- `StatusHeaderWidget`: Moonlit brand header (`🌙 SHIZUKA · SCHOLAR` / `DIGITAL SCHOLAR`) + animated starlight dot.
- `ModernMicButton`: Filigree circular mic trigger with active pulse state.
- `EngineBadgeBar`: Displays active execution engine chip (`⚡ Desktop`, `📚 Hybrid RAG`, `📖 Co-Analyst / Socratic`, `🌐 Live Web`, `💭 Direct`).
