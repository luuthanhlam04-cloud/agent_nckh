# Refactoring Blueprints for `agent_nckh` Large Files

> Measured live via AST profiling. Use these pre-verified seams and traps before cutting any large file.

## 1. Current Complexity Hotspots

| File | Lines | Classes | Methods/Fns | Worst Fn | Primary Issue |
| :--- | :---: | :---: | :---: | :--- | :--- |
| `src/ui/spotlight.py` | 1,233 | 1 | 54 | `_start_ai_mode` (55) | **GodFile (`B003`) + GodClass (`B002`)**: mixes UI layout, AI streaming, TTS queue/player, and VAD/PTT voice flow |
| `src/ui/voice_engine.py` | 905 | 4 | 32 | `_record_loop` (78) | Approaching 1,000-line ceiling; combines recorder + Gemini Live STT + Gemini Batch STT |
| `src/db/hybrid_rag.py` | 788 | 4 | 25 | `ingest_document` (81) | Packs `QdrantManager`, `Neo4jManager`, and `HybridRAG` into 1 file |
| `src/core/orchestrator.py` | 730 | 5 | 20 | `run` (128) | Long streaming generator `run()` (`B001`) + models + critique logic |
| `src/utils/parser.py` | 593 | 4 | 14 | `chunk_by_paragraph` (92) | Combines chunking helpers + `PDFParser` + `PPTXParser` + registry |
| `main.py` | 409 | 0 | 8 | `main` (179) | Long composition root (`B001`) |

---

## 2. Pre-Mapped Safe Extraction Blueprints

### A. `src/ui/spotlight.py` (1,233 lines -> target ~400 lines)
- **Recommended Seam Extraction (Composition over Inheritance)**:
  1. `src/ui/tts_controller.py`: Owns `_tts_worker`, `_media_player`, `_audio_output`, `_audio_queue`, greeting playback, and temp MP3 cleanup.
  2. `src/ui/voice_controller.py`: Owns `_voice_worker`, `_recorder`, VAD stop / PTT start-stop flow, and speculative partials.
  3. Keep `SpotlightWindow` in `src/ui/spotlight.py` as a clean visual coordinator delegating to both controllers.
- **Hidden Traps**:
  - Preserve ALL `pyqtSignal` declarations and `_on_*` slots tracked in `scholar-pyqt-threading/references/signal-catalog.md`.
  - Check `audit_skills.py` drift detection if signals move out of `spotlight.py`.
  - Never import `QtWidgets` inside `workers.py` (`A002`).

### B. `src/ui/voice_engine.py` (905 lines -> target 3 cohesive modules)
- **Recommended Seams**:
  1. `src/ui/audio_recorder.py`: `VoiceRecorder` + Silero VAD ring buffer + RMS level callback.
  2. `src/ui/gemini_stt.py`: `GeminiLiveSTT` + `GeminiSTT` (`ISTTProvider` implementations).
  3. Keep `src/ui/voice_engine.py` as a clean re-export facade (`from src.ui.audio_recorder import VoiceRecorder`, etc.).
- **Hidden Trap**: AST rule `C004 GCDiscipline` explicitly inspects `voice_engine.py` for `gc.collect()` inside `transcribe*`! Keep `gc.collect()` in any extracted `transcribe*` method AND check `rules/tier_c_convention.py` if moving it.

### C. `src/db/hybrid_rag.py` (788 lines -> target 3 cohesive modules)
- **Recommended Seams**:
  1. `src/db/qdrant_manager.py`: `QdrantManager`, `QDRANT_PATH`, `QDRANT_COLLECTION_NAME`, `EmbeddingDimensionMismatch`.
  2. `src/db/neo4j_manager.py`: `Neo4jManager`.
  3. `src/db/hybrid_rag.py`: `HybridRAG` coordinator + **re-export** `QdrantManager`, `Neo4jManager`, `QDRANT_PATH`, `QDRANT_COLLECTION_NAME`, `EmbeddingDimensionMismatch` (critical for `tools/knowledge_health.py`, `tools/reindex.py`, `tools/view_qdrant.py`, and `run_tests.py`!).

### D. `src/core/orchestrator.py` (730 lines) & `main.py` (409 lines)
- In `orchestrator.py`: Extract pure helper steps from `run()` (keeping `yield` inside the generator — **never** violate `A005 GeneratorReturn`!).
- In `main.py`: Split `main()` (179 lines) into private builders in the same file (`_init_logging()`, `_build_knowledge_layer()`, `_build_ai_pipeline()`, `_launch_ui()`). Do NOT create unnecessary extra files for simple boot helpers.

---

## 3. Folder Organization Rules of Thumb

1. **Flat until crowded**: Keep modules flat inside `src/core/`, `src/db/`, `src/services/`, `src/ui/`, `src/utils/` until a single feature cluster has **>= 3 tightly related files** (like `src/services/daily/` or `src/infrastructure/llm/`).
2. **One concept = one clear filename**: Prefer `qdrant_manager.py`, `tts_controller.py`, `voice_controller.py` over vague buckets like `helpers.py`, `misc.py`, `common.py`.
3. **Zero orphan files**: When replacing or consolidating a file, verify with `analyze_refactor.py` that zero callers remain before deleting dead code.
