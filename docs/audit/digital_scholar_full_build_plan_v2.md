# DIGITAL SCHOLAR — FULL-BUILD PLAN V2.1 (FINAL FROZEN & ĐANG THI CÔNG)

**Thay thế:** [digital_scholar_full_build_plan.md](file:///C:/Users/luuth/.gemini/antigravity/brain/7cd62da0-0f3d-4471-a31d-a4d4f451681a/digital_scholar_full_build_plan.md) (V1)
**Cách làm V2.1:** Đã kiểm chứng toàn bộ giả định trên mã nguồn thật (`src/`, `rules/`, `config/`, `tools/`, `run_tests.py`, `pip list`) và chốt cứng toàn bộ quyết định để thực thi trọn gói `W1 → W9` + Walkthrough.
**Đọc kèm:** [README.md](file:///c:/Users/luuth/Desktop/agent_nckh/README.md) · [AGENTS.md](file:///c:/Users/luuth/Desktop/agent_nckh/AGENTS.md)

> [!IMPORTANT]
> **Kết luận ngắn:** V1 đúng hướng nhưng **quá tham, có 5 chỗ sai sự thật so với code, và bỏ sót 6 rủi ro thật**. V2 cắt khoảng 25% khối lượng (chủ yếu ở phần hạ tầng "trông chuyên nghiệp" nhưng chưa có mối đe dọa thật), dồn công sức vào **xương sống bằng chứng (EvidenceSpan + grounding)**, **sửa lỗi voice thật**, và **an toàn dữ liệu**. Vẫn **một bản plan và một lần duyệt**, nhưng khi thi công sẽ đi theo **9 gói công việc có thứ tự, mỗi gói xanh mới sang gói sau**, để không vỡ app giữa chừng.

---

## 0. CÁC SỰ THẬT ĐÃ KIỂM CHỨNG LẠI (BẰNG CHỨNG CHO PHẦN PHẢN BIỆN)

| # | Sự thật trên code | Bằng chứng | Ảnh hưởng tới plan |
| :-: | :--- | :--- | :--- |
| F1 | Kho tri thức hiện chỉ có **1 bài báo** (`2309.15217v2`) | `Obsidian_Vault/01_Inbox`, `02_Knowledge` | Reindex gần như miễn phí, nhưng **không thể đo Precision/Recall hay ablation 5 cấu hình** nếu không tạo tập đánh giá |
| F2 | `src/core/entity_extractor.py:4` import `src.infrastructure.llm.gemini_client` | grep import | Thêm `"src/infrastructure": 3` vào `dependency_map.py` → **Tier A FAIL ngay lập tức** nếu không sửa cùng lúc |
| F3 | `Neo4jManager.upsert_node()` ghép label bằng f-string: `MERGE (n:{node_type} ...)` (dòng 378, 409–411) | `hybrid_rag.py` | `node_type` do LLM trích từ PDF → **nguy cơ Cypher injection**. V1 bỏ sót |
| F4 | Payload Qdrant chỉ có `chunk_type, text, source, page, parent_id` (dòng 172–180) | `hybrid_rag.py` | Không có `section_role`, `document_version`, `paper_id` → EvidenceSpan **bắt buộc reindex** |
| F5 | Watcher **move** file từ `01_Inbox` sang `02_Knowledge` sau khi nạp, có thể đổi tên thêm timestamp (dòng 322–332) | `watchdog_listener.py` | `payload.source` đang trỏ tới **đường dẫn cũ không còn tồn tại** → lỗi thật; link PDF trên Obsidian phải dùng đường dẫn cuối cùng |
| F6 | Không có `calendar_service.py`; Calendar nằm trong `services/daily/workspace_service.py` (`create_calendar_event`, dòng 100–140) | listing | V1 ghi sai tên file |
| F7 | Hiện **không có tool nào do LLM kích hoạt**: tool chạy qua `HybridIntentSniffer` (regex trên lời người dùng), `SemanticInterceptor` (embedding lời người dùng), và `coordinator._handle_export` | `semantic_interceptor.py:126–213`, `coordinator.py` | Đường tấn công "PDF chèn lệnh → tạo lịch/mở app" **hiện không tồn tại**. Taint-propagation của V1 bảo vệ một mối đe dọa chưa có |
| F8 | `pymupdf4llm`, `bs4`, `vieneu` **chưa cài**; đã có `pymupdf 1.28`, `lxml`, `python-docx`, `onnxruntime`, `edge-tts`, `pydantic 2` | `pip list` | Cascade nên dùng thư viện có sẵn; VieNeu là spike |
| F9 | Ngưỡng AST: chỉ `spotlight.py` (1,233 dòng) là GodFile `> 1000`; `voice_engine.py` 905 và `hybrid_rag.py` 788 **không vi phạm** | `check_arch` | Tách `voice_engine.py` không bắt buộc, chỉ thêm rủi ro |
| F10 | Child chunk của parser chỉ ~40 từ (`parser.py:553`) | `NCKHParser` | Câu trích nguyên văn hay vắt qua 2 child chunk → offset phải tính trên `parent_text` |
| F11 | Fast-Track gọi `.result()` tuần tự (`orchestrator.py:588–589`); `conversation_history=""` (dòng 518); import `Orchestrator` sai (`spotlight.py:1101`); `_live_stt = None` ở chế độ VAD (`spotlight.py:992`) | đọc trực tiếp | **Xác nhận đúng** 4 lỗi của V1 |
| F12 | `src/ui/` **không** import `src/db` hay `src/infrastructure` | grep | Luật "siết UI" của V1 đã đúng sẵn, không cần thêm rule mới |
| F13 | `config.py` chỉ 18 dòng, `settings.py` 24 dòng; `src/api/__init__.py` là package rỗng, không thuộc layer nào | listing | Cấu hình mới thêm gọn được; `src/api` nên xóa hoặc map |

---

## 1. TỰ PHẢN BIỆN: 20 LỖI CỦA BẢN V1

### 1.1. Sai sự thật so với code (5)

| # | V1 viết | Thực tế | Sửa ở V2 |
| :-: | :--- | :--- | :--- |
| E1 | "Thêm `src/infrastructure: 3` là việc nhỏ" | Phá A006 ngay (F2) | Gộp chung một thay đổi: thêm layer **và** cho `entity_extractor` nhận `ILLMClient` qua constructor |
| E2 | Sửa `calendar_service.py` | Không tồn tại (F6) | Sửa `workspace_service.py` |
| E3 | Cascade dùng `pymupdf4llm` | Chưa cài (F8) | Cải tiến `_extract_blocks_with_headings` sẵn có trên `fitz`; `pymupdf4llm` chỉ là tùy chọn |
| E4 | Offset EvidenceSpan "trong chunk" | Child chunk 40 từ quá ngắn (F10) | Offset tính trên `parent_text`, lưu thêm `child_chunk_ids` |
| E5 | "Giữ xanh 24 test ở 7 file" kèm `0.0% CPU` | Test chỉ kiểm được `QTimer.isActive() == False`, không đo được CPU | Ghi đúng điều test kiểm được; CPU đo thủ công bằng Task Manager |

### 1.2. Over-engineering (6)

| # | V1 đề xuất | Vì sao thừa | V2 |
| :-: | :--- | :--- | :--- |
| E6 | Taint-propagation `untrusted_context_tainted` + Permission Gate | Không có đường LLM → tool (F7) | Thay bằng **User-Origin Invariant**: tool có side-effect chỉ được kích hoạt từ kênh lời người dùng, không bao giờ parse từ output LLM hay văn bản tài liệu. 1 luật + 1 test, khoảng 20 dòng |
| E7 | ToolPlanner suy diễn lùi tổng quát 5 bước | Chỉ có ~8 tool, chuỗi thực tế dài tối đa 2 bước | **Planner dạng bảng khai báo**: `ToolOperator` + bảng domain→nguồn + precondition, độ sâu ≤ 2. Giữ tinh thần KR&R (precondition/effect, CWA/OWA, 3 trạng thái), bỏ bộ máy search |
| E8 | Tách `voice_engine.py` | Không vi phạm luật (F9), chỉ sửa vài chỗ | **Bỏ**. Chỉ tách `spotlight.py` (GodFile thật) và `hybrid_rag.py` (sẽ phình khi thêm claim/concept) |
| E9 | Nối lại `_on_speculative_partial` | Prefetch trên transcript dở dang nhân số lần gọi embedding + Voyage rerank, lợi ích chưa đo | **Xóa nhánh chết** (YAGNI). Nếu sau này đo thấy cần thì làm lại |
| E10 | `VieNeuONNXTTSProvider` vào thẳng `src/` | Vi phạm Iron Law của `scholar-architect` ("Spike/POC không chạm `src/` khi benchmark chưa đạt") | `tools/benchmark_tts.py` trước; provider vào `src/` **chỉ khi** đạt ngưỡng (hạng mục có điều kiện duy nhất) |
| E11 | Voice Studio là app PyQt6 ~360 dòng | Lõi giá trị là cắt mẫu, nghe thử, đóng gói | **CLI lõi** (`trim / preview / pack`) + vỏ Qt mỏng gọi lại CLI |

### 1.3. Rủi ro thật bị bỏ sót (6)

| # | Rủi ro | Hậu quả | V2 |
| :-: | :--- | :--- | :--- |
| E12 | Cypher label injection (F3) | Một PDF độc hại có thể làm bẩn hoặc phá đồ thị | **Whitelist label/rel-type** (7 role + label cấu trúc), từ chối mọi giá trị khác |
| E13 | `payload.source` trỏ đường dẫn chết (F5) | Link trích dẫn, link Obsidian hỏng | Watcher move **trước**, ghi `doc_path` cuối cùng + `paper_id` vào payload |
| E14 | Mic mở ngay trong khi đang phát câu chào | Mic **thu luôn tiếng câu chào** → STT ra chữ rác | Hotkey voice chỉ phát **earcon < 150 ms**, VAD bỏ qua 150 ms đầu; câu chào dài chỉ phát lúc mở app |
| E15 | Sinh lại Literature Note | **Ghi đè ghi chú tay** của người dùng | Vùng `<!-- ds:auto:start -->…<!-- ds:auto:end -->`; chỉ ghi đè trong vùng này |
| E16 | Đồng bộ `User_Profile.md` khi Obsidian đang ghi file | Mất chỉnh sửa | Ghi nguyên tử + **kiểm tra mtime**: file đổi sau lần đọc thì hủy lượt ghi, đồng bộ lại |
| E17 | VAD rảnh tay mở Gemini Live session với mọi tiếng động | Tốn tiền, nhiều session rác | Chỉ mở session khi VAD xác nhận giọng nói ≥ 250 ms (có pre-roll 500 ms); fallback batch STT |

### 1.4. Mâu thuẫn với chính skill / AGENTS.md (2)

| # | Mâu thuẫn | V2 |
| :-: | :--- | :--- |
| E18 | V1 trộn tách file và thêm tính năng trong cùng nhát cắt; `scholar-architect` cấm ("never refactor behavior and add features in the same commit") | Gói "di dời thuần" (chỉ move code + facade, 0 thay đổi hành vi) tách riêng, có commit riêng |
| E19 | V1 bỏ mất **commit baseline** và **đo latency trước khi sửa** (V7.1 từng có) | Đưa lại thành gói đầu tiên |

### 1.5. Đo lường ảo (1)

| # | V1 | V2 |
| :-: | :--- | :--- |
| E20 | Hứa "Extraction P/R, Contradiction F1, ablation 5 cấu hình" khi kho chỉ có 1 bài (F1) | Tách 2 tầng: **(a) unit test offline** trên fixture tổng hợp, nằm trong cổng CI; **(b) tập đánh giá thật** 6–10 bài EN+VI, khoảng 30 claim và 20 câu hỏi gán nhãn tay, chạy bằng script riêng, **không** chặn cổng CI. Ablation 5 cấu hình để lại cho bài báo NCKH, không phải điều kiện xong build |

---

## 2. TÁM NGUYÊN TẮC TỐI ƯU CỦA V2

1. **Bảo vệ mối đe dọa có thật, không bảo vệ mối đe dọa tưởng tượng.** Mỗi cơ chế an toàn phải chỉ ra được đường tấn công cụ thể trong code.
2. **Xương sống trước, trang trí sau:** `EvidenceSpan` + grounding là thứ mọi tính năng nghiên cứu dựa vào.
3. **Không thêm dependency nặng** khi thư viện đã cài làm được 80%.
4. **Di dời thuần tách khỏi thay đổi hành vi.**
5. **Spike nằm ngoài `src/`** cho tới khi có số đo.
6. **Người dùng là nguồn sự thật** cho hồ sơ tư duy và ghi chú Obsidian: máy không bao giờ ghi đè chữ tay.
7. **Ngưỡng là cấu hình, không phải hằng số:** các con số 0.92 / 0.80 / 0.90 ghi trong `rag.yaml` và hiệu chuẩn trên tập đánh giá.
8. **Chỉ hứa điều đo được:** tiêu chí nghiệm thu tách rõ phần tự động và phần kiểm tay.

---

## 3. BẢN ĐỒ FILE V2 (ĐÃ TINH GỌN)

| Tầng | File | Thao tác | Trần dòng | Ghi chú thay đổi so với V1 |
| :--- | :--- | :---: | :---: | :--- |
| Gov | [dependency_map.py](file:///c:/Users/luuth/Desktop/agent_nckh/rules/dependency_map.py) | MODIFY | ~95 | + `src/infrastructure: 3`, + allow `hashlib, difflib, unicodedata, sqlite3, lxml, onnxruntime` |
| Gov | `docs/adr/ADR-015-evidence-backbone-and-claim-graph.md` | NEW | ~90 | EvidenceSpan, grounding, M5–M7, whitelist Cypher |
| Gov | `docs/adr/ADR-016-cognitive-profile-and-tool-registry.md` | NEW | ~80 | Memory 2 chiều, planner dạng bảng, User-Origin Invariant |
| L0 | [config.py](file:///c:/Users/luuth/Desktop/agent_nckh/src/shared/config.py) / [settings.py](file:///c:/Users/luuth/Desktop/agent_nckh/src/shared/settings.py) | MODIFY | ~40 / ~60 | `TTS_PROVIDER`, `FAST_LLM_MODEL`, `PARTICLES_ENABLED`, `ARXIV_FETCH_ENABLED=false` |
| L0 | [rag.yaml](file:///c:/Users/luuth/Desktop/agent_nckh/config/rag.yaml) / [rag_config.py](file:///c:/Users/luuth/Desktop/agent_nckh/src/shared/rag_config.py) | MODIFY | ~70 / ~110 | Khối `claims:`, `concept_hub:`, `parse_gate:`, `co_analyst:` |
| L0 | [metrics.py](file:///c:/Users/luuth/Desktop/agent_nckh/src/shared/metrics.py) | MODIFY | ~120 | `trace_id`, chặng voice, P50/P95 |
| L0 | `src/utils/text_normalize.py` | NEW | ~70 | NFC, ligature `ﬁ/ﬂ`, nối gạch nối cuối dòng, gom khoảng trắng: dùng chung cho grounding và concept |
| L0 | `src/utils/format_cascade.py` | NEW | ~220 | HTML cục bộ (lxml) → DOCX → PDF → TXT + `ParseQualityReport` |
| L0 | [parser.py](file:///c:/Users/luuth/Desktop/agent_nckh/src/utils/parser.py) | MODIFY | ~560 | Cải tiến sắp xếp block 2 cột, gán `section_role`; giữ `PDFParser`, `PPTXParser`, `NCKHParser` |
| L0 | `src/utils/tts_sanitizer.py` | NEW | ~90 | LaTeX/ký hiệu/trích dẫn → lời đọc |
| L0 | [watchdog_listener.py](file:///c:/Users/luuth/Desktop/agent_nckh/src/utils/watchdog_listener.py) | MODIFY | ~420 | Move trước rồi ghi `doc_path`; thêm handler debounce cho `User_Profile.md` |
| L2 | [interfaces.py](file:///c:/Users/luuth/Desktop/agent_nckh/src/core/interfaces.py) | MODIFY | ~200 | Bỏ `IRetriever` trùng; + `ITTSProvider`; + CRUD trait trong `IMemoryStore` (bỏ `IConceptHub`: chỉ có 1 implementation, vi phạm Rule of Two) |
| L2 | `src/core/contracts/{__init__,evidence,agent,memory,scientific}.py` | NEW | ~35/70/80/55/80 | Như V1, **bỏ** `untrusted_context_tainted`; + `request_origin: "user_voice" \| "user_text" \| "system"` |
| L2 | `src/core/tool_registry.py` | NEW | ~160 | (thay `tool_planner.py`) bảng `ToolOperator`, chọn theo domain → precondition → freshness → cost, độ sâu ≤ 2, trả `PlanTrace` |
| L2 | `src/core/grounding.py` | NEW | ~120 | Validator tất định: exact → normalized → fuzzy (`difflib` ≥ 0.92, gắn nhãn `fuzzy`) |
| L2 | `src/core/claim_extractor.py` | NEW | ~200 | M5 router + M6 gọi LLM theo **lô nhiều chunk/1 lần gọi** |
| L2 | `src/core/concept_hub.py` | NEW | ~210 | M7: acronym regex → so khớp cùng role (embedding cache) → emergent; merge/split |
| L2 | [entity_extractor.py](file:///c:/Users/luuth/Desktop/agent_nckh/src/core/entity_extractor.py) | MODIFY | ~60 | Nhận `ILLMClient` qua DI (sửa F2); ủy quyền sang claim pipeline |
| L2 | [orchestrator.py](file:///c:/Users/luuth/Desktop/agent_nckh/src/core/orchestrator.py) | MODIFY | ~600 | Bỏ `WorkerEngine` (~90 dòng), song song future, nối memory, fast/deep LLM |
| L2 | [coordinator.py](file:///c:/Users/luuth/Desktop/agent_nckh/src/core/coordinator.py) | MODIFY | ~190 | Dùng `tool_registry`, nhánh `co_analyze`, `memory_crud`, `compare_papers` |
| L2 | [semantic_interceptor.py](file:///c:/Users/luuth/Desktop/agent_nckh/src/core/semantic_interceptor.py) | MODIFY | ~300 | Tách `intercept_fast()` (sniffer, không mạng) và `intercept_semantic()` (embedding, chạy ở worker) + cache vector 1 lượt |
| L2 | [prompt_builder.py](file:///c:/Users/luuth/Desktop/agent_nckh/src/core/prompt_builder.py) | MODIFY | ~470 | + prompt claim M6, co-analyst, trait distill, cross-paper; gom prompt từ `memory_consolidator` và `workspace_service` |
| L2 | `src/services/profile_sync.py` | NEW | ~200 | Markdown ↔ SQLite, mtime guard |
| L2 | [memory_consolidator.py](file:///c:/Users/luuth/Desktop/agent_nckh/src/services/memory_consolidator.py) | MODIFY | ~260 | Đề xuất trait; session = ngày; luật gating |
| L2 | `src/services/co_analyst.py` | NEW | ~220 | Local + Global sweep dùng `ContextManager` sẵn có; loại điểm không có `evidence_id` hợp lệ |
| L2 | `src/services/cross_paper.py` | NEW | ~140 | Luật tất định contradiction vs condition_divergence |
| L2 | `src/services/obsidian_note_writer.py` / `canvas_exporter.py` | NEW | ~170 / ~110 | Managed region; link PDF theo `doc_path` |
| L2 | [research_journal.py](file:///c:/Users/luuth/Desktop/agent_nckh/src/services/research_journal.py) / [docx_exporter.py](file:///c:/Users/luuth/Desktop/agent_nckh/src/services/docx_exporter.py) / [workspace_service.py](file:///c:/Users/luuth/Desktop/agent_nckh/src/services/daily/workspace_service.py) | MODIFY | ~120 / ~350 / ~170 | Bỏ prompt tĩnh; ghi `.tmp.docx` + `os.replace`; ledger + kiểm tra khung giờ Calendar |
| L3 | `src/db/qdrant_manager.py` / `neo4j_manager.py` / [hybrid_rag.py](file:///c:/Users/luuth/Desktop/agent_nckh/src/db/hybrid_rag.py) | SPLIT | ~300 / ~330 / ~300 | Facade giữ `QDRANT_PATH`, `QDRANT_COLLECTION_NAME`, `QdrantManager`, `Neo4jManager`, `HybridRAG` (5 tool + `main.py` đang import) |
| L3 | [memory_store.py](file:///c:/Users/luuth/Desktop/agent_nckh/src/db/memory_store.py) | MODIFY | ~400 | Bảng `cognitive_traits`, `side_effect_ledger`, `concept_embeddings`; migration idempotent |
| L3 | `src/infrastructure/tts/edge_tts_provider.py` | NEW | ~100 | Implementation thứ nhất của `ITTSProvider` |
| L3 | `src/infrastructure/tts/vieneu_tts_provider.py` | **CÓ ĐIỀU KIỆN** | ~150 | Chỉ thêm nếu benchmark đạt ngưỡng (mục 4.5) |
| L4 | `src/ui/tts_controller.py` / `voice_controller.py` / [spotlight.py](file:///c:/Users/luuth/Desktop/agent_nckh/src/ui/spotlight.py) | SPLIT | ~250 / ~300 / ~480 | Controller là `QObject` có signal riêng; `SpotlightWindow`, `GlobalHotkeyWorker` vẫn import được từ `spotlight.py` |
| L4 | [voice_engine.py](file:///c:/Users/luuth/Desktop/agent_nckh/src/ui/voice_engine.py) | MODIFY nhỏ | ~910 | Chỉ thêm hook mở Live STT theo VAD; **không tách** |
| L4 | [workers.py](file:///c:/Users/luuth/Desktop/agent_nckh/src/ui/workers.py) / [styles.py](file:///c:/Users/luuth/Desktop/agent_nckh/src/ui/styles.py) / [widgets.py](file:///c:/Users/luuth/Desktop/agent_nckh/src/ui/widgets.py) | MODIFY | ~440 / ~300 / ~480 | `AIWorker` gọi `intercept_semantic`; `TTSWorker` nhận `ITTSProvider`; Moonlit HUD |
| Root | [main.py](file:///c:/Users/luuth/Desktop/agent_nckh/main.py) | MODIFY | ~360 | Tách `_build_rag_stack/_build_core/_build_ui`; wire mọi thứ mới |
| Tools | [reindex.py](file:///c:/Users/luuth/Desktop/agent_nckh/tools/reindex.py) | MODIFY | ~140 | `--confirm`, Dual-Write, backup Qdrant trước khi xóa |
| Tools | `tools/latency_probe.py` | NEW | ~110 | Đo baseline/after từ log `PipelineMetrics` |
| Tools | `tools/benchmark_tts.py` / `tools/voice_studio.py` | NEW | ~160 / ~220 | Spike VieNeu; CLI + vỏ Qt mỏng |
| Tools | `tools/eval_research.py` | NEW | ~180 | Chạy tập đánh giá thật (không nằm trong cổng CI) |
| Vault | `Obsidian_Vault/00_Cognitive_Profile/User_Profile.md` | NEW | ~60 | Mẫu 5 khối |
| Xóa | `src/api/` (rỗng), class `WorkerEngine`, nhánh `_on_speculative_partial` | DELETE | — | Giảm nợ |

**Ước lượng trung thực:** khoảng +3,300 dòng code mới, khoảng −400 dòng code chết, khoảng +1,500 dòng test.

---

## 4. THIẾT KẾ CHI TIẾT ĐÃ SỬA (CHỈ GHI ĐIỂM KHÁC HOẶC MỚI SO VỚI V1)

### 4.1. An toàn & kiến trúc

* **User-Origin Invariant (thay taint gate):** `WorkingState.request_origin` được gán ở `coordinator.process()` từ kênh vào. `tool_registry` từ chối mọi `ToolOperator` có `has_external_side_effect=True` nếu `request_origin == "system"`, và **không có code path nào chuyển output LLM thành lời gọi tool**. Văn bản tài liệu vẫn bọc `<untrusted_document>` trong prompt, nhưng chỉ để LLM không bị "lái" câu trả lời.
* **Whitelist Cypher:** `neo4j_manager` có hằng `ALLOWED_LABELS = {Paper, Section, Chunk, ScientificClaim, Concept, Entity}` và `ALLOWED_RELS`. Label ngoài danh sách → `ValueError` + log. Tên/thuộc tính luôn đi qua tham số `$param`.
* **Sửa A006 cùng lúc:** commit thêm `src/infrastructure: 3` cũng đổi `GeminiEntityExtractor(llm_client: ILLMClient)` và `main.py` truyền `GeminiLLMClient` vào.

### 4.2. Kho tri thức & đồ thị claim

* **EvidenceSpan:** `start/end_offset` tính trên `parent_text`; thêm `child_chunk_ids: tuple[str, ...]` và `grounding_method: "exact" | "normalized" | "fuzzy"`.
* **Grounding:** exact → chuẩn hóa (`text_normalize`) → `difflib.SequenceMatcher` ratio ≥ `claims.fuzzy_min` (mặc định 0.92). Fuzzy vẫn được lưu nhưng gắn nhãn, và co-analyst hiển thị "≈ trích gần đúng".
* **Payload Qdrant mới:** `paper_id`, `document_version` (sha1 nội dung file), `doc_path` (đường dẫn **sau khi move**), `section_title`, `section_role`, `parent_id`, `page`. Reindex 1 bài hiện có là bắt buộc nhưng rẻ.
* **Cascade:** HTML **cục bộ** bằng `lxml` (người dùng lưu trang ar5iv); tự tải ar5iv chỉ chạy khi bật `ARXIV_FETCH_ENABLED` (mặc định tắt). DOCX bằng `python-docx`. PDF dùng `fitz` sắp block theo cột: phân cụm theo `x0` quanh giữa trang, bỏ header/footer lặp ≥ 60% số trang. TXT dùng regex đề mục song ngữ.
* **ParseQualityReport:** gate fail → vẫn nạp Qdrant (tra cứu thô được) nhưng **không** chạy M6/M7, và gắn cảnh báo vào Literature Note.
* **M6 theo lô:** gom 4–6 chunk ứng viên vào một lần gọi `fast_llm`, trả về `list[ClaimExtractionInput]` kèm `chunk_ref`. Với bài khoảng 40 trang, ước tính 8–15 lần gọi Flash.
* **M7:** embedding concept lưu ở bảng SQLite `concept_embeddings(concept_id, label, vector_blob, model)` để không nhúng lại. Ngưỡng `concept_hub.link_min / emergent_max` nằm trong `rag.yaml`. Vùng xám xử lý bằng `fast_llm`.
* **Đồ thị cũ:** node `Entity` cũ giữ nguyên ở chế độ chỉ đọc; truy vấn mới ưu tiên `Concept`/`ScientificClaim`. Sửa `query_entity_chunk_ids` để tìm theo `alt_labels` của concept khớp từ khóa đã tách (không dùng nguyên câu hỏi). Neo4j Aura Free giới hạn khoảng 200k node, dư cho quy mô cá nhân.

### 4.3. Hồ sơ tư duy & Obsidian

* **Session** = một ngày lịch (khớp nhịp `MemoryConsolidator` chạy theo ngày). Luật "≥ 2 session" = xuất hiện ở ≥ 2 ngày khác nhau.
* **Khi nào đồng bộ:** (1) lúc khởi động app; (2) `User_Profile.md` đổi (debounce 2 s, handler riêng trong watcher); (3) trước mỗi lần consolidator chạy; (4) sau mỗi lệnh `memory_crud`.
* **Xung đột:** Markdown thắng với mục `manual`; ghi file bằng tmp + `os.replace`, chỉ khi mtime không đổi kể từ lúc đọc.
* **Literature Note:** chỉ ghi trong managed region; YAML properties chỉ tạo lần đầu và cập nhật các key do máy quản lý (`ds_*`), không xóa key người dùng tự thêm. Link PDF: `[[02_Knowledge/<tên_cuối>.pdf#page=N|tr. N]]`.

### 4.4. Planner, co-analyst, cross-paper

* **`tool_registry`** gồm khoảng 9 operator: `hybrid_rag`, `web_search`, `memory_read`, `memory_crud`, `calendar_read`, `calendar_write`, `docx_export`, `co_analyze`, `compare_papers`. Chọn theo: khớp domain → precondition thỏa (hoặc chèn tối đa 1 bước tiền đề) → nguồn `FRESH` → `cost_tier` thấp nhất. Kết quả mỗi bước gắn `(EpistemicState, SourceHealth, coverage_scope)`.
* **Fast/deep LLM:** dùng lại `orchestrator_config.get_config_for_intent`; thêm `FAST_LLM_MODEL`. `deep_llm` = `WORKER_MODEL` qua `FailoverLLMClient`.
* **Fast-Track:** submit cả 2 future rồi `wait(timeout=cfg)`; nhánh quá giờ trả rỗng kèm `SourceHealth.UNAVAILABLE`. *Bổ sung:* chỉ gọi web cho `daily_task` khi sniffer thấy dấu hiệu cần thông tin thời sự, không gọi mặc định như hiện nay.
* **Co-analyst:** ngân sách lấy từ `ContextManager` (8,000 token): local 60%, global 40%. Output LLM là JSON schema `{gems[], caveats[{type, claim, evidence_id}], question}`; mục nào có `evidence_id` không thuộc tập span đã cấp → loại.
* **Cross-paper (tất định):** cùng concept, polarity ngược nhau → nếu tập `dataset` / `metric` trong `conditions` giao nhau rỗng thì `condition_divergence`, giao nhau khác rỗng thì `direct_contradiction`, thiếu điều kiện thì `undetermined`. LLM chỉ chuẩn hóa `conditions` về concept id.

### 4.5. Voice & UI

* **Hotkey voice:** earcon < 150 ms + mở mic ngay; VAD bỏ 150 ms đầu; câu chào dài chỉ lúc khởi động. Xóa toàn bộ cờ `_waiting_for_greeting` (8 chỗ).
* **VAD + Live STT:** mở session khi có speech ≥ 250 ms, đẩy pre-roll 500 ms; lỗi kết nối → batch STT như cũ.
* **Main thread:** chỉ `intercept_fast()` chạy trên UI thread; `intercept_semantic()` chạy đầu `AIWorker`; vector câu hỏi đi vào `HybridRAG.retrieve_context(query_vector=...)` để không nhúng lại.
* **TTS:** `tts_sanitizer` + tách mệnh đề đầu ở `, ; :` khi > 25 ký tự.
* **VieNeu gate:** `tools/benchmark_tts.py` đo RTF, TTFC, RSS trên 20 câu học thuật. Chỉ thêm provider vào `src/` nếu **RTF ≤ 0.5, RSS ≤ 1.5 GB, và người dùng nghe thấy đạt** (đọc đúng dấu, thuật ngữ Anh chấp nhận được). Không đạt → giữ Edge, ghi kết quả vào ADR.
* **UI:** đặt tên palette **"Moonlit"** (gốc, lấy cảm hứng chứ không dùng tên/ảnh nhân vật có bản quyền). Khung portrait đọc PNG người dùng đặt vào `assets/characters/<id>/{idle,listening,thinking,speaking,insight}.png`; thiếu ảnh → vẽ huy hiệu sao bằng `QPainterPath`. Particles: công tắc `PARTICLES_ENABLED` + dừng timer trong `hideEvent`.

---

## 5. THỨ TỰ THI CÔNG (MỘT LẦN DUYỆT, 9 GÓI CÓ CỔNG XANH)

> [!NOTE]
> Đây **không** phải chia giai đoạn để duyệt lại. Bạn duyệt một lần; tôi chạy hết 9 gói liên tục. Thứ tự chỉ để mỗi gói kết thúc ở trạng thái app chạy được + `verify_gate` xanh + commit riêng, nên lỗi ở gói sau không kéo sập gói trước.

```mermaid
flowchart LR
    W1["W1 Baseline commit + latency probe"] --> W2["W2 Di doi thuan: tach spotlight + hybrid_rag (0 doi hanh vi)"]
    W2 --> W3["W3 Luat kien truc + contracts + sua A006 + whitelist Cypher"]
    W3 --> W4["W4 Sua 6 loi voice/orchestrator + source path"]
    W4 --> W5["W5 Cascade + payload moi + grounding + M5-M7 + reindex"]
    W5 --> W6["W6 Memory 2 chieu + Obsidian notes/canvas"]
    W6 --> W7["W7 Tool registry + co-analyst + cross-paper"]
    W7 --> W8["W8 ITTSProvider + Moonlit HUD + voice studio + benchmark VieNeu"]
    W8 --> W9["W9 Cong nghiem thu tong + latency after + README/skills sync"]
```

| Gói | Nội dung | Skill nạp | Cổng thoát |
| :-: | :--- | :--- | :--- |
| W1 | Commit working tree hiện tại; `tools/latency_probe.py`; chạy 10 câu mẫu (5 gõ, 5 nói) để ghi baseline | debug-verify | Có file `baseline_latency.json` |
| W2 | `analyze_refactor.py` → tách `spotlight.py`, `hybrid_rag.py` thành facade, **không đổi logic** | safe-refactor | `verify_gate` xanh, test facade import xanh, app mở được |
| W3 | `dependency_map`, `contracts/`, `interfaces`, DI cho `entity_extractor`, whitelist Cypher, xóa `src/api` | architect | 0 Tier A FAIL |
| W4 | 6 lỗi (VAD Live STT, earcon, interceptor tách fast/semantic + cache, xóa speculative, future song song + memory, xóa `WorkerEngine`) + `doc_path` | pyqt-threading, voice-stack | Test W4 xanh; chạy tay: nói thử 5 câu không bị dính chữ câu chào |
| W5 | `text_normalize`, `format_cascade`, parser, payload, `grounding`, `claim_extractor`, `concept_hub`, `neo4j_manager` mới, `reindex --confirm` chạy lại bài hiện có | rag-graph | Mọi claim trong Neo4j có `grounding_verified`; câu hỏi tiếng Việt ra node của bài tiếng Anh |
| W6 | Schema SQLite, `profile_sync`, consolidator gating, `obsidian_note_writer`, `canvas_exporter` | cognitive-memory | Sửa / xóa / tick trên Obsidian phản ánh vào SQLite |
| W7 | `tool_registry`, coordinator, `co_analyst`, `cross_paper`, ledger Calendar, docx nguyên tử, gom prompt | cognitive-memory, architect | Plan trace hiện trên HUD; co-analyst có trích dẫn trang |
| W8 | `ITTSProvider` + Edge, `tts_sanitizer`, Moonlit HUD, purge slop, particles, `voice_studio`, `benchmark_tts` (VieNeu theo gate) | anime-ui, voice-stack | `--strict-slop` 0 hits; ảnh 5 trạng thái |
| W9 | 5 lệnh nghiệm thu, đo latency after, cập nhật README + skill references + `audit_skills` | skill-maintainer | Toàn bộ mục 7 đạt |

---

## 6. BỘ TEST V2 (9 FILE MỚI, OFFLINE, `unittest`)

Quy ước chung: `QT_QPA_PLATFORM=offscreen` cho test UI; SQLite `:memory:`; LLM, Neo4j, Qdrant, Edge-TTS đều mock; fixture văn bản tổng hợp đặt ở `tests/fixtures/` (mini-paper EN, mini-paper VI, HTML kiểu ar5iv, DOCX, TXT, PDF 2 cột sinh bằng `fitz`).

| File | Test case (tên hàm rút gọn) |
| :--- | :--- |
| `test_refactor_facades.py` *(W2)* | `test_spotlight_exports_window_and_hotkey` · `test_hybrid_rag_exports_5_symbols_used_by_tools` · `test_split_files_under_line_budget` · `test_no_behavior_signal_change` (so danh sách `pyqtSignal` trước/sau) |
| `test_architecture_safety.py` *(W3)* | `test_infrastructure_layer_registered` · `test_core_does_not_import_infrastructure` · `test_cypher_rejects_unknown_label` · `test_cypher_rejects_label_with_injection_payload` (`"X) DETACH DELETE n //"`) · `test_side_effect_tool_rejected_for_system_origin` · `test_no_code_path_parses_llm_output_into_tool_call` (AST scan) |
| `test_contracts_and_grounding.py` *(W3/W5)* | `test_evidence_id_stable` · `test_span_frozen` · `test_exact_match_offsets_on_parent_text` · `test_quote_spanning_two_child_chunks` · `test_nfc_vs_nfd_vietnamese` · `test_ligature_and_hyphenation` · `test_fuzzy_labeled_not_exact` · `test_fabricated_quote_rejected` · `test_page_mismatch_rejected` · `test_author_vs_agent_origin_separated` · `test_unavailable_source_never_known_false` · `test_known_false_requires_fresh_and_scope` |
| `test_voice_orchestrator_fixes.py` *(W4)* | `test_vad_mode_creates_live_stt_after_250ms` · `test_vad_noise_under_250ms_no_session` · `test_hotkey_starts_mic_immediately` · `test_mic_ignores_first_150ms` · `test_intercept_fast_no_network` · `test_embedding_called_once_per_turn` · `test_fast_track_futures_parallel` (2 nhánh sleep 0.3 s → tổng < 0.45 s) · `test_fast_track_timeout_marks_unavailable` · `test_generate_receives_conversation_history` · `test_worker_engine_removed` · `test_payload_doc_path_exists_after_move` |
| `test_ingestion_and_concepts.py` *(W5)* | `test_html_sections_roles` · `test_docx_heading_levels` · `test_pdf_two_column_reading_order` · `test_header_footer_stripped` · `test_txt_bilingual_section_regex` · `test_parse_gate_fails_garbled_text` · `test_gate_fail_skips_claims` · `test_m5_keeps_method_result_limitation` · `test_m5_drops_references_ack` · `test_m6_batch_maps_chunk_ref` · `test_acronym_alias_en_vi` · `test_vi_en_same_concept` · `test_emergent_concept_created` · `test_merge_and_split` · `test_concept_embedding_cached` · `test_reindex_requires_confirm` |
| `test_cognitive_profile_sync.py` *(W6)* | `test_crud_versioning` · `test_edit_keep_id_is_update_manual` · `test_new_line_gets_id` · `test_removed_line_tombstone` · `test_checkbox_promotes_manual` · `test_consolidator_never_overwrites_manual` · `test_consolidator_never_revives_tombstone` · `test_core_block_goes_pending` · `test_insight_needs_two_days` · `test_mtime_guard_aborts_write` · `test_migration_idempotent` |
| `test_obsidian_outputs.py` *(W6)* | `test_note_yaml_properties` · `test_wikilinks_from_concepts` · `test_pdf_link_uses_final_path` · `test_regen_preserves_user_text_outside_region` · `test_user_yaml_keys_preserved` · `test_canvas_json_schema_valid` |
| `test_planner_coanalyst_crosspaper.py` *(W7)* | `test_domain_to_source_mapping` · `test_precondition_inserts_one_step` · `test_depth_limit_2` · `test_cost_tiebreak` · `test_plan_trace_render` · `test_calendar_ledger_dedup` · `test_orphan_pending_reconciles` · `test_docx_atomic_on_crash` · `test_sweep_budget_60_40` · `test_sweep_fallback_without_neo4j` · `test_points_without_valid_evidence_dropped` · `test_caveat_types_schema` · `test_disjoint_conditions_divergence` · `test_overlap_conditions_contradiction` · `test_missing_conditions_undetermined` · `test_no_inline_prompts_outside_builder` |
| `test_tts_and_anime_ui.py` *(W8)* | `test_sanitizer_latex_frac_alpha` · `test_sanitizer_citations_urls` · `test_first_clause_split` · `test_edge_provider_contract` · `test_provider_selected_by_env` · `test_voice_pack_json_roundtrip` · `test_zero_slop_hits` · `test_five_portrait_states` · `test_missing_portrait_fallback_crest` · `test_hide_stops_particle_timer` · `test_particles_disabled_keeps_filigree` |

Cùng với 24 test hiện có, tổng cộng khoảng **125 test**, chạy offline dưới 15 s.

**Tập đánh giá thật (ngoài cổng CI):** `eval/papers/` gồm 6–10 bài (≥ 2 bài tiếng Việt, ≥ 2 cặp bài cùng chủ đề có kết quả trái chiều), `eval/gold_claims.jsonl` khoảng 30 claim, `eval/questions.jsonl` khoảng 20 câu. `tools/eval_research.py` báo Citation Accuracy, claim P/R, concept resolution, đúng/sai contradiction và latency. **Bạn cần cung cấp hoặc chọn các bài này** (xem mục 8).

---

## 7. TIÊU CHÍ NGHIỆM THU (TÁCH TỰ ĐỘNG / THỦ CÔNG)

**Tự động (bắt buộc):**
- [ ] `verify_gate.py`: 0 Tier A FAIL, khoảng 125/125 test PASS
- [ ] `check_arch.py`: 0 GodFile, không có Tier B WARN mới
- [ ] `render_ui_preview.py --strict-slop --states`: 0 hits, có 5 ảnh trạng thái
- [ ] `audit_skills.py`: 0 drift (đã cập nhật signal/interface mới vào skill references)
- [ ] `production_check.py` (chạy ngoài sandbox vì cần mạng): PASS

**Đo / kiểm tay (ghi vào báo cáo cuối):**
- [ ] Latency P50/P95 trước/sau trên 10 câu mẫu (`latency_probe`), mục tiêu: từ lúc ngừng nói tới chữ đầu tiên giảm rõ rệt ở chế độ VAD
- [ ] 5 lần bấm hotkey voice: không lần nào transcript dính tiếng câu chào/earcon
- [ ] Hỏi tiếng Việt về một khái niệm của bài tiếng Anh → có node đồ thị + trích dẫn trang mở đúng PDF trong Obsidian
- [ ] Sửa / xóa / tick `User_Profile.md` trên Obsidian → SQLite cập nhật trong khoảng 3 s
- [ ] Ẩn HUD → Task Manager cho thấy CPU của process gần 0
- [ ] Benchmark VieNeu: có bảng số + quyết định giữ / bỏ ghi vào ADR

---

## 8. BẢNG CHỐT 5 QUYẾT ĐỊNH THIẾT KẾ MẶC ĐỊNH (ĐÃ KHÓA ĐỂ THI CÔNG FULL)

| # | Hạng mục | Quyết định đã khóa trong V2.1 |
| :-: | :--- | :--- |
| **1** | **An toàn Side-Effect & Injection** | Dùng **User-Origin Invariant** (`request_origin: "user_voice" \| "user_text" \| "system"`) + thẻ bọc `<untrusted_document>` trong prompt + **Whitelist Label/Rel Cypher** trong `Neo4jManager`. |
| **2** | **Nhánh Speculative Prefetch** | **Xóa nhánh chết `_on_speculative_partial`** trong `SpotlightWindow` (giữ chữ ký tùy chọn trên `GeminiLiveSTT.set_on_partial` để tương thích). |
| **3** | **Bộ Kiểm thử & Tập Đánh giá** | Chạy **9 file `unittest` offline** trong cổng CI (`verify_gate.py`) + tạo sẵn bộ khung `tools/eval_research.py` với `eval/questions.jsonl` và `eval/gold_claims.jsonl` neo theo bài `2309.15217v2` (có thể thả thêm bài EN/VI bất kỳ lúc nào). |
| **4** | **Giao diện Moonlit & Portrait** | Dùng bảng màu **Moonlit** (`#120F21 → #1D1631`, viền vàng champagne kép `#E8C589`, chữ ngà ấm `#FFF8F0`). `CharacterPortraitWidget` nạp PNG theo 5 trạng thái nếu có trong `assets/characters/<id>/`, mặc định vẽ **Moonlit Starlight Crest** bằng `QPainterPath`. |
| **5** | **Chuẩn Sạch AST Toàn Hệ Thống** | Đưa kết quả AST Police từ `0 FAIL 13 WARN 5 INFO` về mức **`0 FAIL · 0 WARN · 0 INFO`** (`B001–B008`, `C001–C004`, `M001`). |
