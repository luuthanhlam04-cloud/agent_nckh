# E2E_GAP_AUDIT — Kiểm toán Khe hở Nối dây End-to-End Trên Mã Nguồn Thực tế

> **Phương pháp:** Đọc trực tiếp từng chuỗi gọi hàm (call chain) bắt đầu từ `main.py` và các điểm kích hoạt sự kiện (`SpotlightWindow`, `InboxWatcher`, `MemoryConsolidator`), đối chiếu với các module đã được cài đặt trong V7.0.  
> **Kết quả:** Xác nhận **4 khe hở trọng yếu** yêu cầu kiểm toán và phát hiện thêm **2 khe hở ẩn phát sinh** trong quá trình rà soát code thật (mục 5 & mục 6).

---

## Khe hở 1 — `compare_papers` / `CanvasExporter` → `RequestCoordinator` / `main.py`

- **Các file, class, method liên quan:**
  - `src/core/intent_sniffer.py`: `HybridIntentSniffer.sniff()` (nhận diện `COMPARE_PAPERS`)
  - `src/core/semantic_interceptor.py`: `SemanticInterceptor._dispatch_sniff_result()` (L148–L149)
  - `src/core/coordinator.py`: `_map_intent_to_domain()` (L18–L27), `RequestCoordinator.__init__()` (L33–L49), `RequestCoordinator.process()` (L51–L77)
  - `src/services/cross_paper.py`: `CrossPaperService.compare_claims()` (L90–L127), `compare_claim_pair()` (L30–L87)
  - `src/services/canvas_exporter.py`: `CanvasExporter.export_comparison_canvas()` (L22–L83)
  - `main.py`: `_build_ai_stack()` (L126–L178)
- **Call chain hiện tại khi người dùng hỏi "So sánh bài báo A và B":**
  1. `SpotlightWindow._on_submit()` → `SemanticInterceptor.intercept_fast()` → `_dispatch_sniff_result()` (L148–L149) trả về `({"intent": "compare_papers", "query": text}, "router")`.
  2. `AIWorker.run()` → `RequestCoordinator.process()` (L54–L61) ánh xạ `domain = "cross_paper"`, gọi `ToolRegistry.plan(ws)`.
  3. **Điểm đứt gãy (`coordinator.py` L66–L73):** `if/elif` chỉ rẽ cho `"EXPORT_DOCX"`, `"memory_crud"`, `"co_analyze"`, sau đó rơi vào nhánh `else: yield from self._handle_query(query, intent_type, extra)` → chạy `ReActOrchestrator.run()` như truy vấn RAG bình thường.
- **Phần đã nối:** Nhận diện intent ở `IntentSniffer` & `SemanticInterceptor`, lập kế hoạch `ToolRegistry` cho domain `"cross_paper"`.
- **Phần chưa nối:**
  - `main.py:_build_ai_stack()` không khởi tạo `CrossPaperService(vault_path=VAULT_PATH)` và không truyền vào `RequestCoordinator`.
  - `RequestCoordinator.process()` không có nhánh `elif intent_type == "compare_papers":` để truy xuất `ScientificClaim` từ Neo4j/HybridRAG, chạy `CrossPaperService.compare_claims(..., export_canvas=True)` và trả kết quả kèm đường dẫn `.canvas`.
  - `Neo4jManager` cũng chưa có phương thức truy vấn danh sách `ScientificClaim` theo chủ đề/danh sách `paper_id` để cấp đầu vào cho `CrossPaperService.compare_claims()`.
- **Nguyên nhân:** `CrossPaperService` và `CanvasExporter` được xây và kiểm thử đơn vị (W6–W7) bằng danh sách `ScientificClaim` truyền tay, nhưng bước lắp ráp cuối vào `coordinator.py` và `main.py` bị bỏ sót nhánh xử lý.

---

## Khe hở 2 — `InboxWatcher` → `ClaimExtractor` (M5–M7) → `ConceptHub` → `ObsidianNoteWriter`

- **Các file, class, method liên quan:**
  - `src/utils/watchdog_listener.py`: `InboxWatcher.__init__()` (L84–L108), `InboxWatcher._handle_new_file()` (L210–L237), `InboxWatcher._ingest_chunks_sync()` (L196–L208), `InboxWatcher._save_markdown()` (L238–L247)
  - `src/utils/parser.py`: `parse_document()`, `parse_with_quality_gate()`
  - `src/core/claim_extractor.py`: `ClaimExtractor` (M5–M7)
  - `src/core/concept_hub.py`: `ConceptHub`
  - `src/db/hybrid_rag.py`: `HybridRAG.ingest_document_dual_write()` (L127–L141)
  - `src/db/neo4j_manager.py`: `upsert_scientific_claim()` (L238–L273), `upsert_canonical_concept()` (L219–L236)
  - `src/services/obsidian_note_writer.py`: `ObsidianNoteWriter.write_note()` (L102–L144)
  - `main.py`: `init_watcher()` (L75–L90), `main()` (L290–L297)
- **Call chain hiện tại khi người dùng thả PDF/DOCX/HTML/TXT vào `Obsidian_Vault/01_Inbox/`:**
  1. `InboxEventHandler._handle_event()` → `asyncio.Queue` → `InboxWatcher._handle_new_file()` (L210).
  2. `_wait_for_file_stable()` → `_move_to_final_knowledge_path()` chuyển file sang `02_Knowledge/`.
  3. Gọi `parse_document(final_path)` (L223) — **không gọi `parse_with_quality_gate()`**, nên không có `ParseQualityReport` để chặn tài liệu rác trước bước trích xuất claim.
  4. Gọi `_save_markdown(final_path, chunks)` (L233) ghi file `.md` dump thô (`<!-- Page N -->`), **không gọi `ObsidianNoteWriter.write_note()`**.
  5. Gọi `_ingest_chunks_sync(chunks)` (L234) → `HybridRAG.ingest_document_dual_write(chunks)` chỉ ghi Qdrant + cây vật lý `:Paper -> :Section -> :Chunk` lên Neo4j.
- **Phần đã nối:** Theo dõi file, di chuyển sang `02_Knowledge/` trước khi parse, cập nhật `doc_path`/`source` vĩnh viễn, parse đa định dạng qua `ParserRegistry` (`.pdf/.pptx/.docx/.html/.txt/.md`), Dual-Write vật lý Qdrant + Neo4j.
- **Phần chưa nối:**
  - `ClaimExtractor` (M5–M7) không được gọi trong `watchdog_listener.py` lẫn `tools/reindex.py`.
  - `ConceptHub` không được nạp cache từ `SQLiteMemoryStore` và không chạy giải phân giải khái niệm Anh–Việt trong quá trình nạp tài liệu.
  - `Neo4jManager.upsert_scientific_claim()` và `upsert_canonical_concept()` không có bất kỳ caller nào trong luồng production (chỉ tồn tại định nghĩa method và unit test).
  - `ObsidianNoteWriter.write_note()` không được gọi sau khi nạp xong tài liệu.
  - **Chi tiết tồn đọng:** `watchdog_listener.py` L18 & L96 khởi tạo `self._entity_extractor = GeminiEntityExtractor(llm_client=llm_client)` nhưng không sử dụng ở bất kỳ đâu; đồng thời `src/utils/` (Layer 0) import `src.core.entity_extractor` (Layer 2) chỉ thoát AST `A006` nhờ đặc lệ cũ trong `rules/` (cần xác minh lại tại `rules/tier_a_safety.py`).
- **Nguyên nhân:** Dây chuyền M5–M7, `ConceptHub` và `ObsidianNoteWriter` nằm ở Layer 2 (`src/core/`, `src/services/`), trong khi `watchdog_listener.py` nằm ở Layer 0 (`src/utils/`). Để giữ đúng chiều phụ thuộc `A006`, cần inject một ingestion callback/service từ `main.py` thay vì để `watchdog_listener.py` import trực tiếp Layer 2 — bước callback DI này chưa được triển khai.

---

## Khe hở 3 — `User_Profile` & `<untrusted_document>` → `PromptBuilder.build_answer` / `ReActOrchestrator`

- **Các file, class, method liên quan:**
  - `src/db/memory_store.py`: `SQLiteMemoryStore.get_traits(status="active")`
  - `src/core/orchestrator.py`: `ReActOrchestrator.__init__()` (L133–L148), `_node_generate()` (L216–L238), `_run_fast_track()` (L253–L308)
  - `src/core/context_manager.py`: `ContextManager.build_context()` (L22–L91)
  - `src/core/prompt_builder.py`: `PromptContext` (L26–L48), `PromptBuilder.build_answer()` (L156–L202), `PromptBuilder.format_cognitive_profile()` (L252–L256), `PromptBuilder.build_co_analyst_prompt()` (L259–L285)
  - `main.py`: `_build_ai_stack()` (L148–L156)
- **Call chain hiện tại trong luồng hỏi đáp thường (Fast-Track & Deep-Track):**
  1. `ReActOrchestrator.__init__()` không nhận `memory_store: Optional[IMemoryStore] = None`.
  2. `_node_generate()` (L221–L229) và `_run_fast_track()` (L300–L306) dựng `PromptContext(user_query, rag_context, web_context, conversation_history)` — `PromptContext` **chưa có trường `cognitive_profile`**.
  3. `PromptBuilder.build_answer()` (L182–L186) ghép trực tiếp:
     - `f"TÀI LIỆU NỘI BỘ:\n{ctx.rag_context}"`
     - `f"KẾT QUẢ TÌM KIẾM WEB:\n{ctx.web_context}"`
     **Không bọc `<untrusted_document>...</untrusted_document>`** và **không có chỉ thị chống Prompt Injection** trong `RESEARCH_SYSTEM` / `FAST_SYSTEM` / `WIBU_*_SYSTEM`.
- **Phần đã nối:** `CoAnalystService.analyze()` đã nạp `self._store.get_traits(status="active")`, định dạng bằng `PromptBuilder.format_cognitive_profile()` và bọc `<untrusted_document>` trong `PromptBuilder.build_co_analyst_prompt()` (L268–L282).
- **Phần chưa nối:**
  - Luồng hỏi đáp chính (`ReActOrchestrator` cả Fast-Track lẫn Deep-Track) hoàn toàn không đọc `User_Profile` từ `SQLiteMemoryStore`, nên mọi thiết lập tư duy người dùng ghi trong `User_Profile.md` không ảnh hưởng tới câu trả lời RAG/chat thường.
  - Ngữ cảnh PDF và Web search trong `PromptBuilder.build_answer()` (và `ContextManager.build_context()`) chưa được bọc ranh giới `<untrusted_document>`.
- **Nguyên nhân:** Việc nâng cấp prompt ở W7 tập trung vào `build_co_analyst_prompt()`, chưa mở rộng xuống `PromptContext` và `build_answer()` / `ReActOrchestrator`.

---

## Khe hở 4 — `TTSController` signals → `CharacterPortraitWidget` & `RequestOrigin` propagation

- **Các file, class, method liên quan:**
  - `src/ui/tts_controller.py`: `TTSController.sig_playback_started`, `TTSController.sig_playback_finished` (L22–L23)
  - `src/ui/spotlight.py`: `SpotlightWindow._connect_controller_signals()` (L186–L195), `_on_submit()` (L189–L209), `_start_ai_mode()` (L235–L267), `_on_ai_finished()` (L282–L297), `_on_voice_finished()` (L551–L568)
  - `src/ui/workers.py`: `AIWorker.__init__()` (L43–L55), `_prepare_payload()` (L57–L66)
  - `src/ui/widgets.py`: `CharacterPortraitWidget.VALID_STATES = ("idle", "listening", "thinking", "speaking", "insight")` (L99)
  - `src/core/coordinator.py`: `RequestCoordinator.process()` (L54–L57)
  - `src/core/semantic_interceptor.py`: `_execute_intent()` (L300)
- **Call chain hiện tại:**
  1. **Tín hiệu TTS ↔ Portrait:** `TTSController` định nghĩa `sig_playback_started` và `sig_playback_finished`, nhưng `SpotlightWindow._connect_controller_signals()` (L186–L195) **chỉ nối 6 signal của `self._voice_ctrl`**, không nối 2 signal của `self._tts_ctrl`. Hệ quả: khi âm thanh TTS bắt đầu hoặc kết thúc phát thực tế trên `QMediaPlayer`, `CharacterPortraitWidget` không tự đổi giữa `"speaking"` và `"idle"`. (Hơn nữa, `_on_ai_finished()` L292 đặt `"insight"` nếu `is_playing is False`, nhưng sau khi đọc xong không có slot trả về `"idle"`).
  2. **Lan truyền `RequestOrigin` (`user_voice` vs `user_text`):**
     - Khi người dùng nói xong, `_on_voice_finished(text)` điền chữ vào `self.input_box` rồi gọi `self._on_submit()` (L563–L565) — mất hoàn toàn dấu hiệu rằng đầu vào đến từ giọng nói (`user_voice`).
     - `_on_submit()` truyền `str` trần vào `_start_ai_mode(text)` → `AIWorker(user_input=text, ...)` → `RequestCoordinator._parse_input()` (L86) trả `extra = {}` → `origin = extra.get("request_origin", "user_text")` luôn mặc định `"user_text"`.
     - Khi `AIWorker._prepare_payload()` gọi `semantic_fn()` (VD: `CALENDAR_CREATE`), `SemanticInterceptor._execute_intent()` gọi `workspace_service.create_calendar_event(text, memory_store=self._memory_store)` mà không truyền `request_origin` từ người gọi.
  3. **Lệch tài liệu tên trạng thái:** `CharacterPortraitWidget.VALID_STATES` (L99) dùng `"insight"`, còn `.agents/skills/scholar-pyqt-threading/references/signal-catalog.md` có đoạn ghi `"caution"` (không tồn tại trong `VALID_STATES`, nếu gọi `set_state("caution")` sẽ fallback về `"idle"`).
- **Nguyên nhân:** `TTSController` được tách ở W2 trước khi `CharacterPortraitWidget` ra đời ở W8; phần nối 2 chiều giữa controller âm thanh và portrait widget chưa được bổ sung vào `_connect_controller_signals()`.

---

## Các Khe hở Bổ sung Phát hiện Thêm Khi Đọc Code Thật (Ngoài 4 Mục Ban đầu)

### Khe hở 5 — `MemoryConsolidator.propose_traits()` không được gọi từ `run_consolidation()`
- **Vị trí:** `src/services/memory_consolidator.py` — `propose_traits()` (L72–L134) vs `run_consolidation()` (L136–L153).
- **Thực trạng:** `run_consolidation()` chỉ gọi `self._profile_sync.sync()`, tóm tắt `daily_summaries` bằng `_reduce_with_gemini()`, lưu SQLite và ghi `.consolidation_state`. **Không có bước trích xuất đề xuất trait mới từ hội thoại ngày để gọi `self.propose_traits(...)` và sync lại ra `User_Profile.md`**.
- **Hệ quả:** Dù luật gating 3 khối lõi + 2 ngày độc lập đã được cài đặt và unit-test trong `propose_traits()`, tính năng tự đề xuất đặc điểm tư duy ban đêm **chưa bao giờ tự kích hoạt khi chạy thật**.

### Khe hở 6 — Lệch cấu trúc dict giữa `QdrantManager` (phẳng) và `CoAnalystService._chunk_to_span()` (lồng `metadata`)
- **Vị trí:** `src/db/qdrant_manager.py` L269 & L293 (`get_chunks_by_ids`, `get_section_chunks`) vs `src/services/co_analyst.py` L40–L63 (`_chunk_to_span`).
- **Thực trạng:** `QdrantManager.get_chunks_by_ids()` và `get_section_chunks()` trả dict phẳng (`{"chunk_id": ..., "text": ..., "paper_id": ..., "section_role": ..., "section_title": ..., "doc_path": ...}`), không có key `"metadata"`. Trong khi `_chunk_to_span()` đọc `meta = chunk.get("metadata", {})` rồi lấy `meta.get("section_role", "other")`, `meta.get("section_title", "")`, `meta.get("extraction_method", "pymupdf_bbox")`.
- **Hệ quả:** Khi `CoAnalystService` chạy với `QdrantManager` thật (fallback global sweep hoặc lấy chunk theo ID từ Neo4j), các trường `section_role` bị rơi về `"other"` và `section_title` bị rỗng `""` (unit test không phát hiện ra vì Fake RAG trong `test_planner_coanalyst_crosspaper.py` dựng dict có key `"metadata"`).
