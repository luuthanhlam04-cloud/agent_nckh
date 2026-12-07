# REPO_TREE — Digital Scholar (`agent_nckh`) Current Repository Map

> **Thời điểm quét:** 2026-12-06 (đọc trực tiếp từ filesystem, bỏ qua `.git/`, `venv/`, `__pycache__/`, `.ruff_cache/`, `qdrant_storage/`).  
> **Quy ước cột Trạng thái Runtime:** `Wired` = được gọi trong luồng chạy chính bắt đầu từ `main.py` | `Partial` = mới nối một phần | `Standalone/Unwired` = đã có code & test riêng nhưng chưa nối vào vòng đời runtime chính.

---

## 1. Thư mục Gốc & Entry Points

| File | Dòng | Vai trò | Trạng thái Runtime |
| :--- | :---: | :--- | :---: |
| `main.py` | 336 | Composition Root duy nhất: `load_dotenv()`, `settings.validate()`, DI cho AI Stack, InboxWatcher, PyQt6 Cockpit | `Wired` |
| `production_check.py` | 221 | Trình kiểm định 2 pha: Phase 1 AST Police (`rules/`) + Phase 2 `run_tests.py` | Tool / CI |
| `run_tests.py` | 364 | Bộ 9 nhóm kiểm thử tích hợp cũ (51 `check()` assertions) | Test Suite |
| `AGENTS.md` | — | Hiến pháp kỹ thuật AI Agent (4,345 bytes) | Docs |
| `README.md` | — | Project Handbook & System Architecture V7.0 | Docs |
| `Huong_Dan_Su_Dung.md` | — | Sổ tay người dùng cuối | Docs |
| `config/rag.yaml` | — | Cấu hình embedding, reranker, `parse_gate`, `claims`, `concept_hub`, `co_analyst` | `Wired` |
| `requirements.txt` | — | Danh sách gói Python | Config |

---

## 2. Cây Mã Nguồn `src/` (Phân tầng Clean Architecture)

```text
src/
├── shared/                                  # [Layer 0 — Foundation: Config & Metrics]
│   ├── config.py                  (37d)     # Nơi duy nhất gọi os.getenv()
│   ├── settings.py                (24d)     # Fail-fast validation khi khởi động
│   ├── rag_config.py              (92d)     # Pydantic loader cho config/rag.yaml
│   └── metrics.py                (122d)     # PipelineMetrics, timed(), summarize_percentiles()
│
├── utils/                                   # [Layer 0 — Foundation: Parsing, Watchdog, Sanitizer]
│   ├── text_normalize.py          (89d)     # NFC Tiếng Việt, khử ligature, un-hyphenate
│   ├── format_cascade.py         (329d)     # HTML/arXiv, DOCX, PDF 2-cột, TXT, ParseQualityReport
│   ├── parser.py                 (345d)     # PDFParser, PPTXParser, HTMLParser, DOCXParser, TXTParser, ParserRegistry
│   ├── watchdog_listener.py      (267d)     # InboxWatcher (01_Inbox/ -> 02_Knowledge/ + User_Profile.md hook)
│   └── tts_sanitizer.py           (60d)     # Làm sạch LaTeX/Markdown/URL/citation + tách mệnh đề đầu
│
├── core/                                    # [Layer 2 — Domain Contracts, Interfaces & Reasoning]
│   ├── interfaces.py             (197d)     # 9 Domain ABCs (bổ sung ITTSProvider & IMemoryStore trait CRUD)
│   ├── contracts/
│   │   ├── __init__.py            (66d)     # Re-export toàn bộ Domain Contracts
│   │   ├── evidence.py            (65d)     # EvidenceSpan, Claim, ParseQualityReport, make_evidence_id()
│   │   ├── agent.py              (108d)     # WorkingState, ToolOperator, ExecutionPlan, RequestOrigin, EpistemicState
│   │   ├── memory.py              (40d)     # CognitiveTrait, MemorySyncResult, SideEffectRecord
│   │   └── scientific.py          (67d)     # ScientificClaim, CanonicalConcept, ClaimEdge, CrossPaperConflict
│   ├── intent_sniffer.py         (269d)     # Tầng 0 ($0, <1ms): Regex + Stopword Stripper + MEMORY_CRUD/CO_ANALYZE/COMPARE_PAPERS
│   ├── intents.json               (—)       # Bộ câu neo ngữ nghĩa (anchors)
│   ├── semantic_interceptor.py   (313d)     # intercept_fast() (<1ms UI) + intercept_semantic() (Worker + cache 1 lượt)
│   ├── tool_registry.py          (224d)     # Preconditions/Effects planner + CWA/OWA + chặn system origin
│   ├── coordinator.py            (176d)     # RequestCoordinator (EXPORT_DOCX, memory_crud, co_analyze, query — THIẾU compare_papers)
│   ├── orchestrator.py           (390d)     # ReActOrchestrator (Parallel Fast-Track + Deep-Track + SelfCritiqueAgent)
│   ├── orchestrator_config.py    (142d)     # Cấu hình tham số truy xuất theo intent
│   ├── context_manager.py         (91d)     # Token budgeting 8000 tokens (chưa bọc <untrusted_document>)
│   ├── prompt_builder.py         (378d)     # Kho tập trung Prompt (RESEARCH, FAST, WIBU, CRITIQUE, DAILY, CALENDAR, CO_ANALYST)
│   ├── conversation_memory.py     (72d)     # Sliding window hội thoại ngắn hạn trên RAM
│   ├── grounding.py              (130d)     # GroundingVerifier (exact -> normalized -> bbox -> rejected)
│   ├── claim_extractor.py        (213d)     # M5 Candidate Router ($0) -> M6 Grounded Claims -> M7 Ontology [UNWIRED vào Watchdog]
│   ├── concept_hub.py            (242d)     # ConceptHub song ngữ Anh-Việt + SQLite embedding cache [UNWIRED vào Watchdog]
│   └── entity_extractor.py        (68d)     # GeminiEntityExtractor nhận ILLMClient qua DI [Khởi tạo trong Watchdog nhưng không gọi]
│
├── services/                                # [Layer 2 — Application Services]
│   ├── profile_sync.py           (227d)     # Đồng bộ 2 chiều User_Profile.md <-> SQLite (mtime_ns + os.replace)
│   ├── memory_consolidator.py    (203d)     # APScheduler 0:00 + propose_traits() gating [propose_traits() chưa gọi từ run_consolidation()]
│   ├── co_analyst.py             (180d)     # CoAnalystService (60% Local + 40% Global Sweep + evidence_id filter)
│   ├── cross_paper.py            (127d)     # CrossPaperService (compare_claim_pair + Canvas export) [UNWIRED vào Coordinator/main.py]
│   ├── canvas_exporter.py         (83d)     # Xuất .canvas JSON sang 05_Research_Journal/Canvases/ [UNWIRED vào Coordinator/main.py]
│   ├── obsidian_note_writer.py   (144d)     # Xuất Literature Note có managed region + [[Wikilinks]] + PDF#page [UNWIRED vào Watchdog]
│   ├── docx_exporter.py          (215d)     # Xuất Word chuẩn font Việt + ghi nguyên tử (.tmp.docx -> os.replace)
│   ├── research_journal.py        (91d)     # Ghi Research Gaps + Socratic prompt
│   └── daily/
│       ├── os_service.py          (61d)     # Giờ, mở web, mở app, chỉnh âm lượng
│       ├── media_service.py       (47d)     # Mở/tìm YouTube
│       ├── workspace_service.py  (173d)     # Google Calendar + side_effect_ledger + _reconcile_orphan_pending()
│       └── google_auth.py         (52d)     # OAuth2 token cho Google Calendar
│
├── db/                                      # [Layer 3 — Storage Adapters]
│   ├── hybrid_rag.py             (288d)     # Facade HybridRAG (Dual-Write Physical Tree + Hybrid Search + Rerank)
│   ├── qdrant_manager.py         (306d)     # Qdrant Local CRUD, Parent-Child expansion, get_section_chunks()
│   ├── neo4j_manager.py          (344d)     # Neo4j Aura + Cypher Whitelist + upsert_scientific_claim/canonical_concept
│   ├── memory_store.py           (395d)     # SQLite WAL: daily_summaries, quick_notes, memories, retrieval_log,
│   │                                        #   cognitive_traits, side_effect_ledger, concept_embeddings
│   ├── embeddings.py             (112d)     # LocalEmbedding (e5) & GeminiEmbedding
│   ├── reranker.py               (110d)     # VoyageReranker & NoOpReranker
│   └── knowledge_filter.py        (77d)     # Lọc chất lượng chunk
│
├── infrastructure/                          # [Layer 3 — External AI & TTS Adapters]
│   ├── llm/
│   │   ├── openrouter_client.py   (83d)     # OpenRouter OpenAI-compat streaming client
│   │   ├── gemini_client.py       (76d)     # Google GenAI SDK streaming client
│   │   └── failover_client.py     (77d)     # Auto-failover OpenRouter -> Gemini Direct
│   └── tts/
│       ├── __init__.py            (23d)     # create_tts_provider() factory
│       ├── edge_tts_provider.py   (96d)     # EdgeTTSProvider (ITTSProvider)
│       └── vieneu_tts_provider.py (77d)     # VieNeuONNXTTSProvider (ONNX CPU + fallback Edge)
│
└── ui/                                      # [Layer 4 — PyQt6 Moonlit HUD & Voice Stack]
    ├── spotlight.py              (522d)     # SpotlightWindow Facade [Chưa nối TTSController signals -> portrait & request_origin]
    ├── tts_controller.py         (186d)     # TTSController (hàng đợi TTSWorker + QMediaPlayer)
    ├── voice_controller.py       (195d)     # VoiceController (PTT/VAD + GeminiLiveSTT sau 250ms speech)
    ├── widgets.py                (499d)     # CharacterPortraitWidget, ParticleOverlayWidget, VoiceVisualizerWidget,
    │                                        #   StatusHeaderWidget, EngineBadgeBar, ModernMicButton, build_spotlight_layout
    ├── styles.py                 (125d)     # Moonlit palette (#120F21, #E8C589, #F4B8C8) & QSS
    ├── workers.py                (421d)     # AIWorker, TTSWorker, VoiceWorker, GlobalHotkeyWorker
    ├── tray.py                    (67d)     # System Tray Icon
    ├── silero_vad.py             (119d)     # Silero VAD v6 ONNX Runtime CPU
    ├── voice_engine.py           (922d)     # VoiceRecorder (pre-buffer 500ms, ignore 150ms, 250ms confirm), GeminiLiveSTT, GeminiSTT
    └── voice_errors.py            (40d)     # Phân loại lỗi tầng Voice
```

---

## 3. Governance, Tests, Tools, Eval, Docs & Vault

```text
rules/                                       # AST Architecture Police (19 luật Tier A/B/C + Metrics)
├── __init__.py (80d), base.py (96d), dependency_map.py (60d),
├── tier_a_safety.py (396d), tier_b_quality.py (300d), tier_c_convention.py (182d), metrics_checks.py (61d)

tests/                                       # 16 file unittest = 94 unit/component tests
├── test_architecture_safety.py (68d)        # 6 tests
├── test_cognitive_profile_sync.py (137d)    # 10 tests
├── test_contracts_and_grounding.py (205d)   # 12 tests
├── test_ingestion_and_concepts.py (214d)    # 10 tests
├── test_intent_sniffer.py (64d)             # 5 tests
├── test_obsidian_outputs.py (126d)          # 2 tests
├── test_planner_coanalyst_crosspaper.py (227d) # 8 tests
├── test_refactor_facades.py (90d)           # 4 tests
├── test_research_journal.py (42d)           # 2 tests
├── test_silero_vad.py (32d)                 # 3 tests
├── test_tier_a.py (116d)                    # 7 tests
├── test_tier_b.py (73d)                     # 2 tests
├── test_tier_c.py (26d)                     # 1 test
├── test_tts_and_anime_ui.py (116d)          # 7 tests
├── test_ui_widgets.py (80d)                 # 4 tests
└── test_voice_orchestrator_fixes.py (301d)  # 11 tests

tools/                                       # Công cụ vận hành, benchmark & Voice Studio
├── reindex.py (91d), voice_studio.py (197d), benchmark_tts.py (82d),
├── latency_probe.py (150d), eval_research.py (56d), knowledge_health.py (164d),
├── benchmark_rag.py (151d), view_qdrant.py (70d), test_keys.py (71d),
└── test_sprint_a.py (15d), test_sprint_bc.py (30d)

eval/                                        # Tập mẫu đánh giá (hiện chỉ ở mức smoke 2 mẫu)
├── gold_claims.jsonl (2 mẫu), questions.jsonl (2 mẫu),
└── baseline_latency.json, after_latency.json, tts_benchmark_report.json

docs/
├── roadmap.md, adr/ADR-001..ADR-016 (14 files), engineering/* (7 files)
└── audit/                                   # Hồ sơ kiểm toán kỹ thuật độc lập này

Obsidian_Vault/
├── 00_Cognitive_Profile/User_Profile.md
├── 02_Knowledge/ (2309.15217v2.pdf, 2309.15217v2.md)
├── 03_Agent_Memory/Profile.md
└── 05_Research_Journal/2026-11-13.md

.agents/skills/                              # 9 Project Skills (SKILL.md + references/ + scripts/)
assets/                                      # greeting.mp3, greeting_wibu.mp3 (chưa có assets/characters/*.png)
```

> **Lưu ý tệp bất thường / tồn đọng:**
> - `src/api/__init__.py` đã bị xóa (`D src/api/__init__.py` trong git status) nhưng có thể vẫn mở tab cũ trong editor.
> - `Obsidian_Vault/02_Knowledge/` hiện mới có duy nhất 1 bài báo mẫu (`2309.15217v2.pdf`).
> - `assets/characters/` chưa được tạo (UI dùng starlight crest vẽ bằng `QPainter`).
