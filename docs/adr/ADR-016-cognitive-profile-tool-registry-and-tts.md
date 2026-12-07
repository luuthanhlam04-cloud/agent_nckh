# ADR-016: Dual-Surface Cognitive Profile, Declarative Tool Registry & ITTSProvider

## Status
Accepted

## Context
The assistant's personal memory in SQLite lacked user-visible CRUD editing; daily/research routing mixed direct execution with implicit logic; Google Calendar inserts and DOCX exports lacked side-effect safety; and TTS was hard-wired to `edge-tts` inside `workers.py`.

## Decision
1. **User-Origin Invariant & Table-Driven Registry (`src/core/tool_registry.py`)**: Side-effect operators (`calendar_write`, `docx_export`, `os_action`, `memory_crud`) require `request_origin in ("user_voice", "user_text")`, rejecting `"system"` triggers while capping prerequisite chaining at depth `<= 2`.
2. **Idempotent Side Effects**: Track Google Calendar inserts with a SQLite `side_effect_ledger` + 1-hour pre-insert reconciliation; write `.docx` reports to `.tmp.docx` followed by atomic `os.replace()`.
3. **Dual-Surface Cognitive Profile**: Synchronize `Obsidian_Vault/00_Cognitive_Profile/User_Profile.md` with SQLite `cognitive_traits` (`memory_id`, `version`, `tombstone`, `>= 2` distinct calendar days for auto-distilled insights, immutable `manual` records).
4. **Swappable `ITTSProvider`**: Introduce `ITTSProvider` in `src/core/interfaces.py` (`TTS_PROVIDER=edge|vieneu` in `.env`). VieNeu-TTS v3 Turbo ONNX FP32 stays behind an independent benchmark gate (`tools/benchmark_tts.py`: `RTF <= 0.5`, `RSS <= 1.5 GB`) with automatic fallback to `EdgeTTSProvider`.

## Consequences
- Zero external runtime breakage on machines without local VieNeu weights (`TTS_PROVIDER=edge` default + automatic fallback).
- Clear rollback path via `.env` toggles (`TTS_PROVIDER`, `PARTICLES_ENABLED`, `ARXIV_FETCH_ENABLED`).
