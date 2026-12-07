# Voice Stack Hardware Profile, Benchmarks & $0 Studio Blueprint

## 1. Target Hardware Profile
- **CPU**: Intel Core Ultra 7 155H (Meteor Lake: 6 P-cores + 8 E-cores + 2 LPE-cores = 16 Cores / 22 Threads).
- **RAM**: 16 GB (shared with Windows 11, Qdrant, PyQt6, Silero VAD, and IDE).
- **GPU**: Intel Arc integrated GPU (**NO NVIDIA CUDA**).
- **Local Runtime Policy**: `onnxruntime` CPU execution provider (torch-free, OpenMP across 22 threads) or OpenVINO. Never train heavy neural models locally on CPU — use free Google Colab T4 ($0) if model training is ever needed.

## 2. $0 TTS & Anime Voice Comparison Matrix

| Engine / Stage | CPU 155H Viability | Cost | Best Role in `agent_nckh` |
| :--- | :--- | :---: | :--- |
| **Pre-recorded Character Clips** (`assets/greeting*.mp3`) | 0% CPU, 0ms latency | **$0** | Fixed Japanese/character events (Boot, Greeting, Done, Error) |
| **Azure Edge-TTS** (`vi-VN-HoaiMyNeural`) | ~0% CPU (cloud) | **$0** | Ultra-light baseline & instant `.env` fallback |
| **VieNeu-TTS v3 Turbo ONNX** (`backend="onnx"`) | Target RTF <= 0.50, TTFA <= 450ms (FP32 first, INT8 second) | **$0** | Offline Vietnamese TTS + 3–8s zero-shot clone + inline tags (`[cười]`, `[thở dài]`) |
| **Stage-2 RVC ONNX** (Colab T4 trained -> local ONNX) | Acceptable for short chunks | **$0** | Optional timbre conversion: TTS nails Vietnamese tones -> RVC applies anime seiyuu voice |

## 3. Cross-Lingual Cloning Caution (JP -> VI)
- Direct zero-shot cloning from a Japanese anime clip into Vietnamese risks tone distortion (`hỏi`/`ngã`/`nặng`).
- Recommended progression:
  1. Keep pre-recorded Japanese clips for character events.
  2. Benchmark VieNeu-TTS built-in Vietnamese female voices first.
  3. Test 3–8s clean Vietnamese/anime reference clips via `tools/voice_studio.py`.
  4. If stronger seiyuu timbre is desired without tone loss, layer Stage-2 RVC `.onnx` after clean Vietnamese TTS.

## 4. `voice_pack.json` Schema (Contract between `tools/voice_studio.py` and `agent_nckh`)
```json
{
  "character": "mahiru",
  "provider": "vieneu",
  "voice_id": "default_female",
  "ref_audio": "assets/voices/mahiru/ref_clean_48k.wav",
  "pitch": "+4Hz",
  "rate": "+3%",
  "rvc_onnx_model": "",
  "events": {
    "greeting": "assets/voices/mahiru/events/greeting.mp3",
    "done": "assets/voices/mahiru/events/done.mp3"
  }
}
```

## 5. Mandatory POC Benchmark Protocol (Zero Risk)
Run outside `src/`:
1. Measure model cold-load time (s) and peak RSS RAM (MB).
2. Synthesize an identical 150-word Vietnamese academic paragraph with Edge-TTS and VieNeu ONNX CPU.
3. Record wall time, audio duration, `RTF = wall_time / audio_duration`, and Time-to-First-Chunk (ms).
4. Conduct blind listening before drafting `ADR-015` and implementing `ITTSProvider`.
