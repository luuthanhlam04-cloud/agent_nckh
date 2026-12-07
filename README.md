# DIGITAL SCHOLAR (`agent_nckh`) — PROJECT HANDBOOK & SYSTEM ARCHITECTURE

> **Phiên bản tài liệu:** V7.0-RC (Integrated Research Cockpit & Acceptance Release Candidate)  
> **Vai trò tài liệu:** Nguồn sự thật tổng hợp (Single Source of Truth) cho toàn bộ kiến trúc, luồng nối dây E2E, cơ chế toàn vẹn dữ liệu (`pending_graph_sync`, `synced_to_md`, Staging Reindex Swap), kiểm định AST và hướng dẫn khôi phục dữ liệu của Digital Scholar V7.0-RC.  
> **Tài liệu đi kèm:** [AGENTS.md](AGENTS.md) · [Huong_Dan_Su_Dung.md](Huong_Dan_Su_Dung.md) · `docs/adr/` (`ADR-001` → `ADR-016`).

---

## MỤC LỤC

1. [Định danh Dự án & Triết lý V7.0](#1-định-danh-dự-án--triết-lý-v70)
2. [Kiến trúc Phân tầng (Clean Architecture) & Bất biến Hệ thống](#2-kiến-trúc-phân-tầng-clean-architecture--bất-biến-hệ-thống)
3. [Cấu trúc Thư mục Toàn diện (V7.0 Repository Map)](#3-cấu-trúc-thư-mục-toàn-diện-v70-repository-map)
4. [Đặc tả Các Phân hệ Cốt lõi V7.0](#4-đặc-tả-các-phân-hệ-cốt-lõi-v70)
5. [Thiết kế Cơ sở Dữ liệu, Schema & Hợp đồng Giao tiếp](#5-thiết-kế-cơ-sở-dữ-liệu-schema--hợp-đồng-giao-tiếp)
6. [Hệ thống Kiểm soát Chất lượng (AST Police), Test & Đánh giá](#6-hệ-thống-kiểm-soát-chất-lượng-ast-police-test--đánh-giá)
7. [Hướng dẫn Cài đặt, Vận hành & Kiểm thử](#7-hướng-dẫn-cài-đặt-vận-hành--kiểm-thử)

---

## 1. ĐỊNH DANH DỰ ÁN & TRIẾT LÝ V7.0

| Thuộc tính | Nội dung thực tế (V7.0) |
| :--- | :--- |
| **Tên hệ thống** | **Digital Scholar** — Personal Research Cockpit & Desktop Voice Companion |
| **Nền tảng chạy** | Windows 10/11 (64-bit), Python 3.11 (`.\venv\Scripts\python.exe`), System Tray daemon |
| **Phần cứng mục tiêu** | Intel Core Ultra 7 155H (16C/22T), 16 GB RAM, Intel Arc iGPU (**Không CUDA** → ONNX Runtime CPU) |
| **Giao diện (Presentation)** | PyQt6 **Moonlit Visual Novel HUD** (`Ctrl+Space`), `CharacterPortraitWidget` 5 trạng thái, `ParticleOverlayWidget`, `Alt+V` Voice |
| **Voice Stack** | Silero VAD v6 (ONNX CPU, xác nhận tiếng nói 250ms) + Gemini Live STT ngay trong VAD + `ITTSProvider` (`EdgeTTSProvider` / `VieNeuONNXTTSProvider` + `tts_sanitizer`) + Voice Studio (`tools/voice_studio.py`) |
| **LLM & Suy luận** | `FailoverLLMClient` (OpenRouter Pro → Gemini Direct) + `FAST_LLM_MODEL` (`gemini-2.5-flash`) + `ToolRegistry` (CWA/OWA) |
| **Tri thức & Bộ nhớ** | **Qdrant Local** + **Neo4j Aura** (Dual-Write `ScientificClaim` + `CanonicalConcept` song ngữ Anh–Việt) + **SQLite WAL** (`memory.db`) + **Obsidian Vault** (2-way `User_Profile.md`, Literature Notes, `.canvas`) |
| **Kiểm định tự động** | AST Architecture Police (`check_arch.py` / `verify_gate.py`) + Offline Unit Suite + Research Eval (`tools/eval_research.py`) + AI-Slop UI Linter + Skill Drift Auditor |

---

## 2. KIẾN TRÚC PHÂN TẦNG (CLEAN ARCHITECTURE) & BẤT BIẾN HỆ THỐNG

Hệ thống tuân thủ **Clean Architecture (Ports & Adapters)**, cưỡng chế bởi AST Police (`A006` trong `rules/dependency_map.py`):

```text
  ┌────────────────────────────────────┐   ┌──────────────────────────────────────────┐
  │ Presentation Adapter (src/ui/)     │   │ Infrastructure Adapters                  │
  │ SpotlightWindow (Facade), Styles,  │   │ (src/db/, src/infrastructure/)           │
  │ Moonlit Widgets, TTSController,    │   │ QdrantManager, Neo4jManager, HybridRAG,  │
  │ VoiceController, Workers, SileroVAD│   │ SQLiteMemoryStore, LLM/, TTS/ Providers  │
  └─────────────────┬──────────────────┘   └────────────────────┬─────────────────────┘
                    │ phụ thuộc vào                             │ triển khai (implements)
                    ▼                                           ▼
  ┌───────────────────────────────────────────────────────────────────────────────────┐
  │ Application & Domain Core (src/core/, src/services/)                              │
  │   Domain Ports & Contracts: interfaces.py (9 ABCs), contracts/*                   │
  │   Orchestration: IntentSniffer, SemanticInterceptor, ToolRegistry,                │
  │     RequestCoordinator, ReActOrchestrator, PromptBuilder, GroundingVerifier,      │
  │     ClaimExtractor (M5-M7), ConceptHub (Bilingual), EntityExtractor (DI)          │
  │   Services: ProfileSyncService, MemoryConsolidator, CoAnalystService,             │
  │     CrossPaperReasoningService, ObsidianNoteWriter, CanvasExporter,               │
  │     DocxExporter, ResearchJournal, daily/ (with side_effect_ledger & Origin Guard)│
  └───────────────────────────────────────┬───────────────────────────────────────────┘
                                          ▼
  ┌───────────────────────────────────────────────────────────────────────────────────┐
  │ Shared Foundation (src/shared/, src/utils/)                                       │
  │   config.py, settings.py, rag_config.py, metrics.py, text_normalize.py,           │
  │   format_cascade.py, parser.py, watchdog_listener.py, tts_sanitizer.py            │
  │   [LUẬT THÉP: Layer 0 KHÔNG import bất kỳ layer nội bộ nào khác]                  │
  └───────────────────────────────────────────────────────────────────────────────────┘
    * Composition Root duy nhất: main.py (DI cho AI Stack, Watcher & Qt Cockpit)
```

### Bất biến Bảo mật & An toàn Dữ liệu (V7.0)
1. **7 Luật Tier A (`A001`–`A006`, `A008`):** Main Thread không blocking I/O, Worker không import `QtWidgets`, Generator không `return <val>`, `SemanticInterceptor` là Pure Router, `load_dotenv()` duy nhất ở `main.py`, không `except:` nuốt lỗi.
2. **User-Origin Invariant & `<untrusted_document>` Boundary:** Tác vụ tạo side-effect ngoài (`Google Calendar`, xuất báo cáo) yêu cầu `request_origin in ("user_voice", "user_text")` và đi qua `side_effect_ledger` để đảm bảo idempotency; văn bản PDF/Web được bọc thẻ `<untrusted_document>` chống Prompt Injection.
3. **Cypher Label/Rel Whitelist (`neo4j_manager.py`):** Kiểm tra nhãn nút và quan hệ qua `validate_node_label` / `validate_rel_type` trước khi dựng truy vấn Cypher.
4. **Hồ sơ Tư duy `manual` & `tombstone` bất khả xâm phạm:** Mục do người dùng tự sửa/xóa trên `User_Profile.md` không bao giờ bị ghi đè hoặc hồi sinh tự động.

---

## 3. CẤU TRÚC THƯ MỤC TOÀN DIỆN (V7.0 REPOSITORY MAP)

```text
agent_nckh/
├── main.py                              # Composition Root gọn (<80 dòng/hàm), wiring DI đầy đủ
├── production_check.py                  # Kiểm định 2 pha: AST Police + Dynamic Suite
├── run_tests.py                         # Bộ integration tests end-to-end
├── AGENTS.md                            # Hiến pháp kỹ thuật (loaded cho mọi AI Agent)
├── Huong_Dan_Su_Dung.md                 # Sổ tay người dùng cuối
├── config/
│   └── rag.yaml                         # Cấu hình parse_gate, claims, concept_hub, co_analyst, reranker
├── eval/
│   ├── gold_claims.jsonl                # Tập chuẩn kiểm chứng trích xuất ScientificClaim
│   ├── questions.jsonl                  # Bộ câu hỏi đánh giá HybridRAG + Cross-Paper
│   ├── baseline_latency.json            # Mốc độ trễ trước tối ưu
│   └── after_latency.json               # Mốc độ trễ sau hoàn thiện V7.0
├── src/
│   ├── shared/                          # [Layer 0] config.py, settings.py, rag_config.py, metrics.py
│   ├── utils/                           # [Layer 0] text_normalize.py, format_cascade.py, parser.py,
│   │                                    #           watchdog_listener.py, tts_sanitizer.py
│   ├── core/                            # [Layer 2]
│   │   ├── interfaces.py                # 9 Domain ABCs (bổ sung ITTSProvider, trait CRUD)
│   │   ├── contracts/                   # evidence.py, agent.py, memory.py, scientific.py
│   │   ├── intent_sniffer.py            # Tầng 0 (<1ms, $0) + Stopword Stripper + CO_ANALYZE/MEMORY_CRUD
│   │   ├── intents.json                 # Anchor vectors
│   │   ├── semantic_interceptor.py      # intercept_fast() (<1ms UI) + intercept_semantic() (off-thread)
│   │   ├── tool_registry.py             # Operator Preconditions/Effects + CWA/OWA planning
│   │   ├── coordinator.py               # RequestCoordinator nối UI <-> ToolRegistry/CoAnalyst/Orchestrator
│   │   ├── orchestrator.py              # ReActOrchestrator (Parallel Fast-Track + Deep-Track + Memory)
│   │   ├── prompt_builder.py            # Nơi DUY NHẤT chứa toàn bộ prompt (Daily, CoAnalyst, Profile...)
│   │   ├── grounding.py                 # GroundingVerifier (exact -> normalized -> bbox -> rejected)
│   │   ├── claim_extractor.py           # M5 Candidate Router -> M6 Grounded Claims -> M7 Ontology
│   │   ├── concept_hub.py               # Đồng bộ thực thể song ngữ Anh-Việt qua canonical_id
│   │   ├── entity_extractor.py          # Trích xuất đồ thị qua ILLMClient DI
│   │   ├── conversation_memory.py       # Sliding window ngắn hạn
│   │   └── context_manager.py           # Quản lý ngân sách token & ranh giới untrusted_document
│   ├── services/                        # [Layer 2]
│   │   ├── document_ingestion_service.py # Cầu nối Layer 2: Dual-Write -> M5-M7 -> ConceptHub -> ObsidianNoteWriter
│   │   ├── profile_sync.py              # Đồng bộ 2 chiều (atomic transaction + synced_to_md + .conflict.md)
│   │   ├── memory_consolidator.py       # Hội tụ đêm + propose_traits() + gating 2 ngày & ngữ cảnh độc lập
│   │   ├── co_analyst.py                # Panoramic Co-Analyst (60% Local default cấu hình + 40% Global Sweep)
│   │   ├── cross_paper.py               # So sánh đa bài báo qua Neo4j query_scientific_claims + Canvas
│   │   ├── obsidian_note_writer.py      # Sinh Literature Notes có [[Wikilinks]] & link PDF#page=
│   │   ├── canvas_exporter.py           # Xuất sơ đồ đối chiếu JSON Canvas (.canvas) sang Obsidian
│   │   ├── docx_exporter.py             # Xuất Word atomic (.tmp -> replace) + fallback timestamp khi Word khóa
│   │   ├── research_journal.py          # Nhật ký nghiên cứu & gợi ý Socratic
│   │   └── daily/                       # os_service, media_service, workspace_service (ZoneInfo HCM + ds_dedup_key)
│   ├── infrastructure/                  # [Layer 3]
│   │   ├── llm/                         # openrouter_client.py, gemini_client.py, failover_client.py
│   │   └── tts/                         # edge_tts_provider.py, vieneu_tts_provider.py, create_tts_provider()
│   ├── db/                              # [Layer 3]
│   │   ├── hybrid_rag.py                # Facade Dual-Write & Hybrid Retrieval
│   │   ├── qdrant_manager.py            # Vector CRUD + parent/section expansion + payload schema mới
│   │   ├── neo4j_manager.py             # Whitelisted Cypher, ScientificClaim & ConceptHub Dual-Write
│   │   ├── embeddings.py, reranker.py, knowledge_filter.py
│   │   └── memory_store.py              # SQLite WAL: cognitive_traits, side_effect_ledger, concept_embeddings
│   └── ui/                              # [Layer 4]
│       ├── spotlight.py                 # Moonlit Visual Novel HUD Facade (<620 dòng)
│       ├── tts_controller.py            # Hàng đợi câu nói, sanitize + ITTSProvider + QMediaPlayer
│       ├── voice_controller.py          # Silero VAD 250ms confirmation + GeminiLiveSTT (kể cả VAD mode)
│       ├── styles.py, widgets.py        # Bảng màu Moonlit (#120F21, #E8C589), CharacterPortrait, Particles
│       ├── workers.py, tray.py, voice_engine.py, silero_vad.py, voice_errors.py
├── rules/                               # AST Police (tier_a_safety, tier_b_quality, tier_c_convention, metrics)
├── tests/                               # Bộ unittest offline toàn diện (bao gồm 7 suite mới từ W2-W8)
├── tools/                               # reindex.py (--confirm), voice_studio.py, benchmark_tts.py,
│                                        # latency_probe.py, eval_research.py, knowledge_health.py...
├── docs/adr/                            # ADR-001 .. ADR-016
└── Obsidian_Vault/                      # 00_Cognitive_Profile/User_Profile.md, 01_Inbox, 02_Knowledge,
                                         # 03_Agent_Memory, 04_Schedules, 05_Research_Journal, 06_Canvas
```

---

## 4. ĐẶC TẢ CÁC PHÂN HỆ CỐT LÕI V7.0

1. **Hợp đồng Dữ liệu Miền (`src/core/contracts/`):** Khóa chặt cấu trúc `EvidenceSpan` (bắt buộc trích dẫn kèm `grounding_method`), `WorkingState`/`ToolOperator` (CWA/OWA), `CognitiveTrait` (phân biệt `manual`, `distilled`, `pending_review`, `tombstone`) và `ScientificClaim`/`CanonicalConcept`.
2. **Tối ưu Chuỗi Voice & Điều phối (`W4`):**
   - Bật `GeminiLiveSTT` ngay khi `Silero VAD` xác nhận tiếng nói liên tục `>= 250ms` (giảm độ trễ kết thúc câu 1.5–2.5s), bỏ chặn `_waiting_for_greeting` khi mở mic.
   - Tách `SemanticInterceptor.intercept_fast()` (<1ms, không gọi mạng trên Main Thread) và `intercept_semantic()` (chạy trên `AIWorker`, tái sử dụng cache vector cho RAG).
   - Xóa hàm pre-fetch chết `_on_speculative_partial`, song song hóa Fast-Track (`ThreadPoolExecutor` + timeout), và sửa `InboxWatcher` di chuyển file sang `02_Knowledge/` **trước** khi parse để mọi `doc_path` khớp đường dẫn vĩnh viễn.
3. **Chuỗi Tri thức Song ngữ & M5–M7 Graph (`W5`):**
   - `format_cascade.py`: ưu tiên nguồn sạch arXiv HTML/LaTeX → DOCX → PDF (giữ bố cục 2 cột bằng PyMuPDF) → TXT.
   - `ClaimExtractor` (M5 Selective Router \$0 → M6 JSON Schema bắt buộc trích `verbatim_quote` được `GroundingVerifier` kiểm chứng → M7 Dynamic Ontology) + `ConceptHub` tự gom khái niệm Anh–Việt về chung `canonical_id` trên Neo4j.
4. **Trí nhớ Tư duy Hai Chiều & Hệ sinh thái Obsidian (`W6`):**
   - Người dùng chỉnh sửa trực tiếp `Obsidian_Vault/00_Cognitive_Profile/User_Profile.md` (hoặc tick `- [x]` duyệt đề xuất ở mục `Pending Review`) → `ProfileSyncService` dùng khóa `mtime_ns` + ghi nguyên tử cập nhật vào SQLite.
   - Đêm về `MemoryConsolidator` áp dụng luật Gating: 3 khối lõi luôn vào hàng chờ duyệt, chỉ `active_insight` xuất hiện ở >= 2 ngày lịch độc lập mới tự kích hoạt.
5. **Đồng Phân Tích Toàn Cảnh, Đối chiếu Đa Bài báo & Moonlit HUD (`W7`–`W8`):**
   - `CoAnalystService`: ghép 60% ngân sách Local + 40% quét cấu trúc toàn bài để chỉ ra *Methodological Gem* và 4 loại *Hidden Caveat* kèm `evidence_id` kiểm chứng được.
   - `CrossPaperReasoningService` + `CanvasExporter`: phát hiện xung đột giả định/chỉ số giữa nhiều bài báo và xuất trực tiếp file `.canvas` vào `06_Canvas/`.
   - Giao diện `Moonlit Visual Novel HUD` (bảng màu `#120F21 → #1D1631`, viền vàng champaign `#E8C589`, chân dung 5 trạng thái, hạt sakura nghỉ khi ẩn) đi kèm `tools/voice_studio.py` (\$0 GUI/CLI).

---

## 5. THIẾT KẾ CƠ SỞ DỮ LIỆU, SCHEMA & HỢP ĐỒNG GIAO TIẾP

| Hệ lưu trữ | Vị trí / Kết nối | Bảng / Collection / Graph chính |
| :--- | :--- | :--- |
| **Qdrant Local** | `qdrant_storage/` | Collection `scholar_knowledge` (`paper_id`, `doc_path`, `section_role`, `section_title`, `parent_id`, `extraction_method`, `document_version`) |
| **Neo4j Aura** | `NEO4J_URI` | `(:Paper)-[:HAS_SECTION]->(:Section)-[:HAS_CHUNK {qdrant_id}]`, `(:ScientificClaim)-[:HAS_EVIDENCE]->(:EvidenceSpan)`, `(:CanonicalConcept)` (có Whitelist Label/Rel) |
| **SQLite (WAL)** | `%LOCALAPPDATA%\DigitalScholar\memory.db` | `daily_summaries`, `quick_notes`, `memories`, `retrieval_log`, `cognitive_traits`, `side_effect_ledger`, `concept_embeddings` |

---

## 6. HỆ THỐNG KIỂM SOÁT CHẤT LƯỢNG (AST POLICE), TEST & ĐÁNH GIÁ

- **AST Police (`rules/`):** Kiểm tra tự động toàn bộ mã nguồn qua `check_arch.py` và `verify_gate.py` (`0 FAIL · 0 WARN · 0 INFO`).
- **Offline Unit Suites (`tests/`):** Bao phủ toàn bộ luồng từ `W2 → W8` (refactoring facades, architecture invariants & Cypher whitelist, voice/orchestrator fixes, format cascade & grounding, bilingual concepts & claims, bidirectional profile sync & Obsidian notes/canvas, ToolRegistry/Co-Analyst/Cross-Paper/Workspace idempotency, ITTSProvider/sanitizer/Moonlit UI).
- **Eval & Benchmarks (`tools/`):** `latency_probe.py`, `benchmark_tts.py`, `eval_research.py` (chạy trên `eval/gold_claims.jsonl` & `eval/questions.jsonl`).

---

## 7. HƯỚNG DẪN CÀI ĐẶT, VẬN HÀNH & KIỂM THỬ

```powershell
# 1. Cổng kiểm chứng nhanh (Offline-safe: AST Police + Toàn bộ Unit Tests + Git Hygiene)
.\venv\Scripts\python.exe .agents\skills\scholar-debug-verify\scripts\verify_gate.py

# 2. Kiểm tra AST Clean Architecture toàn cục
.\venv\Scripts\python.exe .agents\skills\scholar-architect\scripts\check_arch.py

# 3. Kiểm tra giao diện Moonlit HUD (5 trạng thái) & AI-Slop Linter
.\venv\Scripts\python.exe .agents\skills\scholar-anime-ui\scripts\render_ui_preview.py --strict-slop --states --out moonlit_preview.png

# 4. Kiểm tra độ đồng bộ Bộ 9 AI Skills
.\venv\Scripts\python.exe .agents\skills\scholar-skill-maintainer\scripts\audit_skills.py

# 5. Đánh giá chất lượng trích xuất & độ trễ cục bộ
.\venv\Scripts\python.exe tools\eval_research.py
.\venv\Scripts\python.exe tools\latency_probe.py --out eval\after_latency.json

# 6. Mở $0 Anime Voice Studio (GUI tạo Voice Pack cho VieNeu-TTS)
.\venv\Scripts\python.exe tools\voice_studio.py --gui

# 7. Tái lập chỉ mục an toàn (Qdrant + Neo4j Dual-Write, tự sao lưu trước khi ghi)
.\venv\Scripts\python.exe tools\reindex.py --confirm

# 8. Khởi chạy Digital Scholar V7.0 (PowerShell Administrator để bắt phím tắt toàn cục)
.\venv\Scripts\python.exe main.py
```
