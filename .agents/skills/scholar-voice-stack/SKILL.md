---
name: scholar-voice-stack
description: >-
  Voice pipeline & $0 Anime Voice Studio engineering for Digital Scholar
  (agent_nckh): Silero VAD v6 ONNX, Gemini Live/Flash STT, Hybrid Intent
  Sniffer & Vietnamese Stopword Stripper, swappable TTS Providers (Azure
  Edge-TTS & VieNeu-TTS v3 Turbo Local ONNX CPU), Voice Pack Builder
  (tools/voice_studio.py), and pre-recorded character audio events. Use when
  modifying voice_engine.py, silero_vad.py, intent_sniffer.py, TTSWorker,
  benchmarking VieNeu-TTS, or building/tuning female anime voices on Intel
  Core Ultra 7 155H (no NVIDIA CUDA).
  Trigger phrases: "TTS", "VieNeu", "Edge-TTS", "Silero VAD", "STT",
  "voice pipeline", "intent sniffer", "stopword", "audio greeting",
  "voice clone", "voice studio", "voice pack", "RVC ONNX".
---

# Digital Scholar Voice Stack & $0 Anime Voice Studio

## Iron Laws

1. **HARDWARE REALITY (NO CUDA)**: Target machine is **Intel Core Ultra 7 155H (16C/22T), 16 GB RAM, Intel Arc iGPU**. Never install PyTorch CUDA or train heavy neural voice models locally on CPU. Local inference MUST use **ONNX Runtime CPU** (`precision="fp32"` first, test `int8` second) or OpenVINO. Any RVC/model training uses free Google Colab T4 ($0), exporting `.onnx` back to CPU.
2. **DUAL-CHANNEL VOICE SEPARATION**:
   - **Character UI Events** (`assets/greeting.mp3`, `assets/greeting_wibu.mp3`, or `assets/voices/<char>/events/*.mp3`): Always use **pre-recorded audio files** (0% CPU, 0ms latency, authentic seiyuu voice).
   - **Dynamic Agent Responses (Vietnamese)**: Synthesize via swappable `ITTSProvider` in `TTSWorker` (`edge-tts` baseline; `VieNeu-TTS v3 Turbo ONNX` local offline candidate).
3. **ZERO-RISK POC FIRST**: Never integrate a new TTS/STT/RVC engine into `src/` before running an isolated benchmark outside `src/` measuring RTF, Time-to-First-Audio, peak RAM, and side-by-side listening quality.
4. **IN-MEMORY PCM & AST `C004` GC DISCIPLINE**: Audio capture stays in-memory PCM16 (`16000Hz`, Mono), preserving `500ms` pre-speech ring buffer and `1.5s` trailing silence. Any `transcribe*` method in `src/ui/voice_engine.py` MUST call `gc.collect()` (enforced by AST rule `C004 GCDiscipline`).
5. **PURE ROUTER BOUNDARY (`A008`)**: `intent_sniffer.py` and `semantic_interceptor.py` only classify intents/slots; OS actions belong strictly in `src/services/daily/`.

## Swappable `ITTSProvider` & Voice Pack Standard

1. **Interface (`src/core/interfaces.py`)**: Define `ITTSProvider(ABC)` (`synthesize_to_file`, `warmup`, `close`) once a second provider (`VieNeuONNXTTSProvider`) passes POC.
2. **1-Second `.env` Rollback (`src/shared/config.py`)**: Gate via `TTS_PROVIDER=edge|vieneu`, `TTS_VOICE`, `TTS_REF_AUDIO`, `TTS_PITCH`, `TTS_RATE`.
3. **Voice Pack Layout (`tools/voice_studio.py` -> `agent_nckh`)**:
   ```text
   assets/voices/<character_slug>/
   ├── voice_pack.json     # provider, voice_id, ref_audio, pitch, rate, emotion_tags, events map
   ├── ref_clean_48k.wav   # 3-8s Silero-VAD-trimmed reference audio for VieNeu zero-shot clone
   └── events/             # greeting.mp3, thinking.mp3, done.mp3, error.mp3
   ```
4. Read [references/voice-hardware-benchmarks.md](./references/voice-hardware-benchmarks.md) before benchmarking TTS, tuning anime voices, or evaluating Stage-2 TTS+RVC ONNX.

## Intent Sniffer Rules (`src/core/intent_sniffer.py`)

- Fast path budget: **$0 API, <1ms**.
- Pipeline: Punctuation normalization -> Regex Co-occurrence -> Vietnamese Stopword Stripper -> Slot Confidence Gate (`len(slot) >= 2`). Empty/ambiguous slots must return a clarification prompt.
- Every new spoken pattern requires regression tests in `tests/test_intent_sniffer.py`.

## Verification

```powershell
.\venv\Scripts\python.exe -m unittest tests.test_silero_vad tests.test_intent_sniffer tests.test_tier_c -v
.\venv\Scripts\python.exe .agents\skills\scholar-architect\scripts\check_arch.py
```
