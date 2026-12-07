# Digital Scholar Architecture Map (V7.0)

## Table of Contents
1. [Layer Topology & Full AST Rule Inventory](#1-layer-topology--full-ast-rule-inventory)
2. [Domain Interfaces Inventory](#2-domain-interfaces-inventory)
3. [Module & Tools Ownership Map](#3-module--tools-ownership-map)
4. [Recent Refactors & Extension Points](#4-recent-refactors--extension-points)

---

## 1. Layer Topology & Full AST Rule Inventory

Defined in `rules/dependency_map.py`, `rules/tier_a_safety.py`, `rules/tier_b_quality.py`, `rules/tier_c_convention.py`, and `rules/metrics_checks.py`:

| Layer # | Directory | Role | Allowed Internal Imports |
| :---: | :--- | :--- | :--- |
| **4** | `src/ui/` | Presentation (Moonlit PyQt6 HUD, Controllers, Workers, Voice UI) | Layers 4, 3, 2, 0 |
| **3** | `src/db/`, `src/infrastructure/` | Infrastructure (Qdrant, Neo4j, SQLite, LLM clients, TTS providers) | Layers 3, 2 (`interfaces.py`, `contracts/`), 0 |
| **2** | `src/core/`, `src/services/` | Application (Contracts, Orchestrator, Sniffer, Co-Analyst, Exporters, Sync) | Layers 2, 0 (use Domain interfaces for Layer 3!) |
| **0** | `src/shared/`, `src/utils/` | Foundation (Config, Settings, Metrics, Parsers, Cascade, Watchdog, Sanitizer) | Layer 0 only (NEVER import higher layers) |

### Complete Active AST Rules
- **Tier A (CI FAIL)**:
  - `A001 SleepBan`: No `time.sleep()` in `src/ui/` or `main.py`.
  - `A002 UIImportBan`: No `QtWidgets`/`QWidget`/`QMainWindow`/`QApplication`/`QDialog` in `workers.py`.
  - `A003 LoadDotenvOnce`: `load_dotenv()` only in `main.py` (or inside `if __name__ == "__main__":`).
  - `A004 NoBareExcept`: No bare `except:` or silent `except Exception: pass` without `logger`.
  - `A005 GeneratorReturn`: No `return <value>` inside generator functions (`yield`).
  - `A006 DependencyDirection`: No upward imports across layers.
  - `A008 PureRouter`: `semantic_interceptor.py` cannot import `subprocess`, `yt_dlp`, `googleapiclient`, `webbrowser`, or call `os.startfile`.
- **Tier B (WARN)**:
  - `B001 LongFunction (>80)`, `B002 LongClass (>500)`, `B003 GodFile (>1000)`, `B004 TodoTracking` (`TODO`/`FIXME`/`HACK`/`XXX`), `B005 ConfigRule` (`os.getenv` outside `config.py`/`settings.py`), `B006 LoggingRule` (`logging.basicConfig` outside entry points), `B007 StructuredGating` (`response_mime_type="application/json"` MUST pair with `response_schema`), `B008 NoPrint` (`print()` outside `__main__`).
- **Tier C (WARN/INFO)**:
  - `C001 WorkerNaming` (`*Worker` suffix for `QThread`/`QRunnable`), `C002 SignalNaming` (`sig_*` prefix), `C003 SlotNaming` (`_on_*` prefix on `@pyqtSlot`), `C004 GCDiscipline` (`gc.collect()` inside `transcribe*` in `voice_engine.py`), `TypeHint` on public functions.

---

## 2. Domain Interfaces Inventory (`src/core/interfaces.py`)

| Interface | Current Implementations | Extension Target |
| :--- | :--- | :--- |
| `IKnowledgeStore` | `QdrantManager` (`src/db/qdrant_manager.py`, re-exported by `hybrid_rag.py`) | Additional vector stores |
| `IEmbedding` | `LocalEmbedding`, `GeminiEmbedding` (`src/db/embeddings.py`) | Local ONNX/BGE-M3 |
| `IRetriever` | `HybridRAG` (`src/db/hybrid_rag.py`) | `CrossGraphRetriever` |
| `ILLMClient` | `GeminiLLMClient`, `OpenRouterLLMClient`, `FailoverLLMClient` (`src/infrastructure/llm/`) | `OllamaLLMClient` (Offline Fallback) |
| `IParser` | `PDFParser`, `PPTXParser`, `CascadeDocumentParser` (`src/utils/parser.py`, `format_cascade.py`) | `VisionChartParser` |
| `IReranker` | `NoOpReranker`, `VoyageReranker` (`src/db/reranker.py`) | Local CrossEncoder ONNX |
| `IMemoryStore` | `SQLiteMemoryStore` (`src/db/memory_store.py`) — includes `CognitiveTrait` CRUD, `side_effect_ledger`, `concept_embeddings` | DuckDB / Postgres |
| `ISTTProvider` | `GeminiLiveSTT`, `GeminiSTT` (`src/ui/voice_engine.py`) | Local Whisper ONNX / PhoWhisper |
| `ITTSProvider` | `EdgeTTSProvider`, `VieNeuONNXTTSProvider` (`src/infrastructure/tts/`) | Future voice packs / RVC ONNX |

---

## 3. Module & Tools Ownership Map

- **Entry & Composition Root**: `main.py` (single `load_dotenv()`, calls `settings.validate()`, small `<80`-line helpers `_build_ai_stack`, `_run_qt_cockpit`, `_cleanup_components`). Required `.env` keys validated in `src/shared/settings.py`: `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `OBSIDIAN_VAULT_PATH`.
- **Contracts (`src/core/contracts/`)**: `evidence.py` (`EvidenceSpan`, `Claim`, `make_evidence_id`), `agent.py` (`WorkingState`, `ToolOperator`, `ExecutionPlan`, `RequestOrigin`), `memory.py` (`CognitiveTrait`, `MemorySyncResult`), `scientific.py` (`ScientificClaim`, `CanonicalConcept`, `ClaimEdge`, `CrossPaperConflict`).
- **Core Routing, Grounding & Reasoning (`src/core/`)**: `intent_sniffer.py`, `semantic_interceptor.py` (`intercept_fast` / `intercept_semantic` propagating `request_origin`), `tool_registry.py`, `coordinator.py` (including `compare_papers`), `orchestrator.py` (loads Cognitive Profile + `<untrusted_document>` boundaries), `prompt_builder.py`, `grounding.py`, `claim_extractor.py`, `concept_hub.py`, `entity_extractor.py` (uses `ILLMClient` DI), `conversation_memory.py`, `context_manager.py`.
- **Database & Graph (`src/db/`)**: `hybrid_rag.py` (facade + `pending_graph_sync` reconciliation & `delete_document`), `qdrant_manager.py` (deterministic UUIDv5 + nested `metadata`), `neo4j_manager.py` (Cypher Whitelist + `query_scientific_claims` + `cleanup_stale_paper_chunks`), `embeddings.py`, `reranker.py`, `knowledge_filter.py`, `memory_store.py` (SQLite WAL + `pending_graph_sync` + `synced_to_md` + `side_effect_ledger`).
- **Services (`src/services/`)**: `document_ingestion_service.py` (Layer 2 DI bridge for Watchdog -> M5-M7 -> ConceptHub -> ObsidianNoteWriter), `profile_sync.py` (atomic transaction + `.conflict.md`), `memory_consolidator.py` (wires `propose_traits()` + independent topic check), `co_analyst.py`, `cross_paper.py`, `obsidian_note_writer.py`, `canvas_exporter.py`, `docx_exporter.py` (atomic + `PermissionError` fallback), `research_journal.py`, `daily/` (`os_service.py`, `media_service.py`, `workspace_service.py` with `Asia/Ho_Chi_Minh`, `ds_dedup_key`, `NEEDS_REVIEW`/`FAILED`).
- **Foundation & Utilities (`src/shared/`, `src/utils/`)**: `config.py`, `settings.py`, `rag_config.py`, `metrics.py`, `text_normalize.py` (`deterministic_chunk_uuid`), `format_cascade.py`, `parser.py`, `watchdog_listener.py` (pure Layer 0 + `01_Inbox/` quarantine `_failed/`), `tts_sanitizer.py`.
- **UI & Voice (`src/ui/`)**: `spotlight.py` (facade preserving `user_voice` origin + TTS portrait signals), `tts_controller.py`, `voice_controller.py` (non-blocking `_AsyncLiveStreamBridge` thread), `styles.py` (Moonlit palette), `widgets.py` (`CharacterPortraitWidget` 5 states + `"caution" -> "insight"` alias, `ParticleOverlayWidget`), `workers.py`, `tray.py`, `voice_engine.py`, `silero_vad.py`, `voice_errors.py`.
- **Diagnostic, Eval & Studio Tools (`tools/`)**:
  - `tools/knowledge_health.py`, `tools/benchmark_rag.py`, `tools/view_qdrant.py`, `tools/test_keys.py`.
  - `tools/reindex.py`: **Staging Swap Mode** — requires `--confirm`, builds into staging dir, verifies point count, swaps 2-step with rollback, and cleans stale Neo4j chunks.
  - `tools/voice_studio.py`: GUI/CLI Voice Pack Builder (`--gui`, `--pack`, `--prepare-dataset`, `--validate`).
  - `tools/benchmark_tts.py`, `tools/latency_probe.py` (on-disk parser/WAL/local Qdrant), `tools/eval_research.py` (8 papers, 30 claims, 20 questions pilot).

---

## 4. Recent Refactors & Extension Points

1. **Completed Strangler-Fig Migrations (V7.0)**:
   - `hybrid_rag.py` -> `qdrant_manager.py` + `neo4j_manager.py` + facade.
   - `spotlight.py` -> `tts_controller.py` + `voice_controller.py` + Moonlit HUD facade (`0` GodFile/LongClass).
   - `src/core/contracts/` package established (`ADR-015` Evidence Backbone & Claim Graph, `ADR-016` Cognitive Profile, ToolRegistry & `ITTSProvider`).
2. **Next ADR slot**: `ADR-017` (e.g. Offline Ollama Reasoning Adapter or Vision Chart/Formula Parser).
