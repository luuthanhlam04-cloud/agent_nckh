# TEST_INVENTORY — Kiểm kê Toàn bộ 94 Unit Tests & 51 Integration Assertions

> **Nguyên tắc kiểm toán:** Mọi tên file, class, method, số dòng và phân loại `Mock/Real` dưới đây được trích xuất trực tiếp bằng AST trên mã nguồn thực tế (`tests/test_*.py` và `run_tests.py`).  
> **Làm rõ mối quan hệ 2 bộ test:**
> - **Suite A (`verify_gate.py` → `unittest discover tests/`):** **16 file, 94 test methods**. Hoàn toàn tách biệt với `run_tests.py` (không giao nhau). Chạy offline hoàn toàn, dùng stub/fake/in-memory SQLite/tempdir và `QT_QPA_PLATFORM=offscreen`.
> - **Suite B (`production_check.py` → `run_tests.py`):** **9 block TEST, 51 `check()` assertions**. Là bộ kiểm thử hồi quy kế thừa từ các sprint trước; nhiều mục thực chất kiểm tra cấu trúc mã nguồn (`inspect.getsource`) hoặc chạm vào `qdrant_storage/` thật trên đĩa.
> - **Không có test nào bị `unittest.skip`**, nhưng **nhiều test dùng Mock/Stub hoặc Fallback offline**, do đó `PASS` **không đồng nghĩa** đã kiểm chứng toàn luồng E2E trên dữ liệu và dịch vụ cloud thật.

---

## Phần I — Danh sách Đầy đủ 94 Unit / Component Tests (`tests/`)

### 1. `tests/test_architecture_safety.py` (6 tests)
| # | Test Case | Dòng | Mục tiêu | Dependency (Real / Mock) | Phạm vi được kiểm chứng / Giới hạn |
| :-: | :--- | :---: | :--- | :--- | :--- |
| 1 | `test_infrastructure_layer_registered` | L16–19 | Kiểm tra `"src/infrastructure"` thuộc Layer 3 trong `rules/dependency_map.py` | Real (`LAYER_MAP`) | Xác nhận mapping tĩnh; không kiểm runtime DI |
| 2 | `test_core_does_not_import_infrastructure` | L21–36 | Quét AST `src/core/` cấm import `src.infrastructure` | Real (AST scan) | Kiểm tra tĩnh import bậc 1 |
| 3 | `test_cypher_rejects_unknown_label` | L38–43 | `validate_node_label` từ chối nhãn lạ | Real (`neo4j_manager`) | Kiểm hàm whitelist cục bộ; không gọi Neo4j thật |
| 4 | `test_cypher_rejects_label_with_injection_payload` | L45–49 | Chặn payload injection như `Paper) RETURN n //` | Real (`neo4j_manager`) | Kiểm hàm whitelist cục bộ |
| 5 | `test_working_state_system_origin_and_epistemic_guards` | L51–57 | `WorkingState` với `request_origin="system"` & `EpistemicState` | Real (`contracts/agent.py`) | Kiểm invariant trên dataclass |
| 6 | `test_no_code_path_parses_llm_output_into_tool_call` | L59–64 | Chặn `request_origin="system"` khi gọi `create_calendar_event` | Mock (`patch`) | Kiểm guard tại hàm calendar; không gọi Google API thật |

### 2. `tests/test_cognitive_profile_sync.py` (10 tests)
| # | Test Case | Dòng | Mục tiêu | Dependency (Real / Mock) | Phạm vi được kiểm chứng / Giới hạn |
| :-: | :--- | :---: | :--- | :--- | :--- |
| 7 | `test_crud_versioning` | L30–36 | Tăng `version` khi cập nhật trait trong `SQLiteMemoryStore` | Real SQLite `:memory:` | Kiểm SQL CRUD cục bộ; không test crash giữa commit |
| 8 | `test_edit_keep_id_is_update_manual` | L38–48 | Sửa câu giữ `[mem_xxx]` trên Markdown → cập nhật `manual` | Real SQLite `:memory:` + `tempfile` | Kiểm luồng đồng bộ tuần tự 1 luồng |
| 9 | `test_new_line_gets_id` | L50–58 | Thêm dòng bullet mới trên Markdown → tự cấp `mem_id` | Real SQLite `:memory:` + `tempfile` | Kiểm parser Markdown → SQLite → render |
| 10 | `test_removed_line_tombstone` | L60–67 | Xóa dòng trên Markdown → đánh dấu `tombstone` | Real SQLite `:memory:` + `tempfile` | Kiểm xóa mềm 1 phía |
| 11 | `test_checkbox_promotes_manual` | L69–78 | Tick `- [x]` ở mục Pending Review → thăng cấp `active/manual` | Real SQLite `:memory:` + `tempfile` | Kiểm thăng cấp checkbox |
| 12 | `test_consolidator_never_overwrites_manual_or_revives_tombstone` | L80–91 | `MemoryConsolidator.propose_traits()` không đè `manual` / không hồi sinh `tombstone` | Real SQLite `:memory:` | Chỉ gọi trực tiếp `propose_traits()`, **chưa test qua `run_consolidation()`** |
| 13 | `test_core_block_goes_pending` | L93–103 | 3 khối cốt lõi luôn vào `pending_review` | Real SQLite `:memory:` | Kiểm gating logic cục bộ |
| 14 | `test_insight_needs_two_days` | L105–121 | `active_insight` cần 2 ngày lịch mới chuyển `active` | Real SQLite `:memory:` | Kiểm đếm ngày lịch; không kiểm trùng nguồn lặp |
| 15 | `test_mtime_guard_aborts_write` | L123–128 | `_atomic_write_if_unchanged` hủy ghi khi `mtime_ns` đổi | Real `tempfile` | Chỉ test hàm ghi đơn lẻ, **không test race condition toàn bộ `sync()`** |
| 16 | `test_migration_idempotent` | L130–133 | Gọi `migrate_schema()` lặp lại không lỗi | Real SQLite `:memory:` | Kiểm DDL idempotency |

### 3. `tests/test_contracts_and_grounding.py` (12 tests)
| # | Test Case | Dòng | Mục tiêu | Dependency (Real / Mock) | Phạm vi được kiểm chứng / Giới hạn |
| :-: | :--- | :---: | :--- | :--- | :--- |
| 17 | `test_evidence_id_stable` | L15–20 | `make_evidence_id` tất định cho cùng đầu vào | Real (pure Python) | Kiểm hash ID |
| 18 | `test_span_frozen` | L22–36 | `EvidenceSpan` bất biến (`FrozenInstanceError`) | Real (pure Python) | Kiểm dataclass frozen |
| 19 | `test_exact_match_offsets_on_parent_text` | L38–54 | `GroundingVerifier` khớp `exact` & tính offset đúng | Real (`grounding.py`) | Text tổng hợp ngắn; chưa test PDF scan/bảng |
| 20 | `test_quote_spanning_two_child_chunks` | L56–74 | Khớp quote vắt ngang 2 child chunks qua parent text | Real (`grounding.py`) | Text tổng hợp |
| 21 | `test_nfc_vs_nfd_vietnamese` | L76–91 | Chuẩn hóa NFC/NFD Tiếng Việt khớp `normalized` | Real (`text_normalize.py`) | Kiểm Unicode Tiếng Việt |
| 22 | `test_ligature_and_hyphenation` | L93–108 | Khử ligature `ﬁ`/`ﬂ` và gạch nối xuống dòng | Real (`text_normalize.py`) | Kiểm văn bản mẫu |
| 23 | `test_fuzzy_labeled_not_exact` | L110–126 | Khớp gần đúng không bao giờ gắn nhãn `exact` | Real (`grounding.py`) | Kiểm gán nhãn grounding_method |
| 24 | `test_fabricated_quote_rejected` | L128–141 | Từ chối trích dẫn bịa đặt | Real (`grounding.py`) | Kiểm chống hallucination quote |
| 25 | `test_page_mismatch_rejected` | L143–157 | Từ chối khi lệch số trang | Real (`grounding.py`) | Kiểm kiểm tra trang |
| 26 | `test_author_vs_agent_origin_separated` | L159–188 | Tách `author_stated` vs `agent_inferred` trên `Claim` | Real (`contracts/evidence.py`) | Kiểm cấu trúc contract |
| 27 | `test_unavailable_source_never_known_false` | L190–193 | Nguồn `UNAVAILABLE` không suy ra `KNOWN_FALSE` | Real (`contracts/agent.py`) | Kiểm hàm logic epistemic |
| 28 | `test_known_false_requires_fresh_and_scope` | L195–201 | `KNOWN_FALSE` yêu cầu nguồn `FRESH` & trong phạm vi bao phủ | Real (`contracts/agent.py`) | Kiểm hàm logic epistemic |

### 4. `tests/test_ingestion_and_concepts.py` (10 tests)
| # | Test Case | Dòng | Mục tiêu | Dependency (Real / Mock) | Phạm vi được kiểm chứng / Giới hạn |
| :-: | :--- | :---: | :--- | :--- | :--- |
| 29 | `test_html_sections_roles` | L45–60 | Parse HTML trích xuất `section_role` | Real (`format_cascade.py`) + `tempfile` | HTML tổng hợp đơn giản; chưa test arXiv HTML thật nhiều MathML |
| 30 | `test_docx_heading_levels` | L62–75 | Parse DOCX giữ phân cấp Heading 1/2 | Real (`python-docx`) + `tempfile` | File DOCX tạo động nhỏ |
| 31 | `test_pdf_two_column_reading_order_and_header_footer_stripped` | L77–95 | PDF 2 cột đọc đúng thứ tự & bỏ header/footer | Real (`fitz`/PyMuPDF) + `tempfile` | PDF tạo động bằng PyMuPDF (sạch); chưa test PDF thật có bảng/hình/OCR |
| 32 | `test_txt_bilingual_section_regex` | L97–110 | Nhận diện đề mục Anh–Việt trong file TXT | Real (`format_cascade.py`) + `tempfile` | Text mẫu |
| 33 | `test_parse_gate_fails_garbled_text_and_skips_claims` | L112–119 | Parse Quality Gate chặn văn bản rác | Real (`parser.py`) + `tempfile` | Text rác nhân tạo |
| 34 | `test_m5_keeps_method_result_limitation_drops_references_ack` | L121–132 | M5 Router giữ Method/Result/Limitation, bỏ References | Real (`claim_extractor.py`) | Danh sách chunk mẫu |
| 35 | `test_m6_batch_maps_chunk_ref_and_grounding` | L134–165 | M6 giải mã JSON + đối chiếu `GroundingVerifier` | **Stub LLM (`_StubLLM`)** | Không gọi Gemini thật; chỉ test parser JSON + grounding trên output giả |
| 36 | `test_acronym_alias_and_vi_en_same_concept_and_cache` | L167–191 | Gom alias Anh–Việt về chung `canonical_id` + cache SQLite | Real SQLite `:memory:` + fake embedder | Không dùng model embedding thật |
| 37 | `test_emergent_concept_created_and_merge_split` | L193–206 | Tạo khái niệm mới & merge/split `ConceptHub` | Real (`concept_hub.py`) | In-memory, không ghi Neo4j thật |
| 38 | `test_reindex_requires_confirm` | L208–210 | `tools/reindex.py` trả mã 2 nếu thiếu `--confirm` | Real (`tools/reindex.py`) | Chỉ test nhánh abort, **không test nhánh chạy reindex + backup + Neo4j** |

### 5. `tests/test_intent_sniffer.py` (5 tests)
| # | Test Case | Dòng | Mục tiêu | Dependency (Real / Mock) | Phạm vi được kiểm chứng / Giới hạn |
| :-: | :--- | :---: | :--- | :--- | :--- |
| 39 | `test_youtube_clean_slot` | L14–26 | Lột stopword ra tên bài hát sạch | Real (`intent_sniffer.py`) | Regex thuần |
| 40 | `test_youtube_home_page` | L28–34 | Bắt lệnh mở trang chủ YouTube | Real (`intent_sniffer.py`) | Regex thuần |
| 41 | `test_youtube_clarification_on_empty_slot` | L36–42 | Slot rỗng → yêu cầu làm rõ | Real (`intent_sniffer.py`) | Regex thuần |
| 42 | `test_volume_controls` | L44–54 | Bắt tăng/giảm/tắt âm lượng | Real (`intent_sniffer.py`) | Regex thuần |
| 43 | `test_passthrough_to_rag` | L56–60 | Câu hỏi học thuật trượt qua Tầng 0 | Real (`intent_sniffer.py`) | Regex thuần (chưa test 3 intent mới `MEMORY_CRUD`/`CO_ANALYZE`/`COMPARE_PAPERS` trong file này) |

### 6. `tests/test_obsidian_outputs.py` (2 tests)
| # | Test Case | Dòng | Mục tiêu | Dependency (Real / Mock) | Phạm vi được kiểm chứng / Giới hạn |
| :-: | :--- | :---: | :--- | :--- | :--- |
| 44 | `test_note_yaml_wikilinks_pdf_link_and_user_preservation` | L67–105 | Sinh YAML + `[[Wikilinks]]` + `#page=` + giữ ghi chú tay ngoài managed region | Real (`obsidian_note_writer.py`) + `tempfile` | Chạy độc lập; chưa test gọi từ `InboxWatcher` |
| 45 | `test_canvas_json_schema_valid` | L107–122 | File `.canvas` hợp lệ JSON có nodes & edges | Real (`canvas_exporter.py`) + `tempfile` | Chạy độc lập; chưa test gọi từ `RequestCoordinator` |

### 7. `tests/test_planner_coanalyst_crosspaper.py` (8 tests)
| # | Test Case | Dòng | Mục tiêu | Dependency (Real / Mock) | Phạm vi được kiểm chứng / Giới hạn |
| :-: | :--- | :---: | :--- | :--- | :--- |
| 46 | `test_domain_to_source_mapping_and_cost_tiebreak` | L44–54 | `ToolRegistry` chọn đúng tool theo domain & chi phí | Real (`tool_registry.py`) | Logic lập kế hoạch đơn vị |
| 47 | `test_precondition_inserts_one_step_and_depth_limit_2` | L56–65 | Chèn tối đa 1 bước precondition, giới hạn depth <= 2 | Real (`tool_registry.py`) | Logic lập kế hoạch đơn vị |
| 48 | `test_system_origin_blocked_for_side_effects` | L67–71 | `ToolRegistry` chặn `request_origin="system"` khi `prefer_write=True` | Real (`tool_registry.py`) | Kiểm planner, không test qua UI |
| 49 | `test_calendar_ledger_dedup_and_orphan_pending_reconciles` | L73–135 | Chống tạo trùng Calendar & đối soát bản ghi `PENDING` mồ côi | Real SQLite `:memory:` + **Fake Calendar Service & Fake Extractor** | Chứng minh logic reconciliation hoạt động; chưa test OAuth2/Google API thật |
| 50 | `test_docx_atomic_on_crash` | L137–156 | Crash khi lưu `.docx` không làm hỏng file cũ & không để lại `.tmp` | **Fake Orchestrator + `patch` crash** + `tempfile` | Chứng minh atomic write cục bộ |
| 51 | `test_sweep_budget_60_40_fallback_and_evidence_drop` | L158–201 | Co-Analyst fallback sang Qdrant khi Neo4j lỗi & loại điểm có `evidence_id` bịa | **Fake RAG + Dummy LLM** | Không test định dạng payload phẳng thật của `QdrantManager.get_section_chunks()` |
| 52 | `test_cross_paper_condition_rules` | L203–217 | Phân biệt `supports`, `condition_divergence`, `direct_contradiction`, `undetermined` + xuất `.canvas` | Real (`cross_paper.py`) + `tempfile` | Chạy trên 4 `ScientificClaim` dựng sẵn, chưa đọc từ Neo4j thật |
| 53 | `test_no_inline_prompts_outside_builder_in_refactored_services` | L219–223 | Kiểm không còn chuỗi prompt cứng trong `memory_consolidator.py` & `workspace_service.py` | Real (text check) | Kiểm tĩnh |

### 8. `tests/test_refactor_facades.py` (4 tests)
| # | Test Case | Dòng | Mục tiêu | Dependency (Real / Mock) | Phạm vi được kiểm chứng / Giới hạn |
| :-: | :--- | :---: | :--- | :--- | :--- |
| 54 | `test_spotlight_exports_window_and_hotkey` | L19–24 | Facade `spotlight.py` export đủ symbol cũ | Real (`QApplication` offscreen) | Kiểm tương thích API |
| 55 | `test_hybrid_rag_exports_5_symbols_used_by_tools` | L26–43 | Facade `hybrid_rag.py` export đủ 7 symbol | Real import | Kiểm tương thích API |
| 56 | `test_split_files_under_line_budget` | L45–72 | Kiểm tra giới hạn dòng file/class/hàm của 6 file đã tách | Real (AST scan) | Kiểm kích thước mã nguồn |
| 57 | `test_no_behavior_signal_change` | L74–86 | Đảm bảo 13 `pyqtSignal` cũ vẫn tồn tại | Real class attrs | Chỉ kiểm tồn tại thuộc tính, không kiểm emit runtime |

### 9. `tests/test_research_journal.py` (2 tests)
| # | Test Case | Dòng | Mục tiêu | Dependency (Real / Mock) | Phạm vi được kiểm chứng / Giới hạn |
| :-: | :--- | :---: | :--- | :--- | :--- |
| 58 | `test_record_gap_and_read` | L21–32 | Ghi và đọc gap vào file ngày Markdown | Real + `tempfile` | I/O file cục bộ |
| 59 | `test_socratic_prompt_generation` | L34–37 | Sinh gợi ý câu hỏi Socratic | Real (pure Python) | Chuỗi template |

### 10. `tests/test_silero_vad.py` (3 tests)
| # | Test Case | Dòng | Mục tiêu | Dependency (Real / Mock) | Phạm vi được kiểm chứng / Giới hạn |
| :-: | :--- | :---: | :--- | :--- | :--- |
| 60 | `test_silero_vad_initialization` | L15–16 | Nạp model ONNX Silero VAD v6 CPU | Real ONNX Runtime | Kiểm nạp model thật trên CPU |
| 61 | `test_silence_detection` | L18–23 | Khung âm thanh toàn số 0 trả `False` | Real ONNX Runtime | Chỉ test im lặng tuyệt đối; chưa test nhiễu nền/giọng nói thật |
| 62 | `test_reset` | L25–27 | `reset_states()` không lỗi | Real ONNX Runtime | Reset trạng thái nội bộ |

### 11. `tests/test_tier_a.py` (7 tests) · `test_tier_b.py` (2 tests) · `test_tier_c.py` (1 test) = 10 tests
| # | File & Test Case | Dòng | Mục tiêu | Dependency | Phạm vi được kiểm chứng |
| :-: | :--- | :---: | :--- | :--- | :--- |
| 63–69 | `test_tier_a.py`: `test_a001_sleep_ban`, `test_a002_no_ui_in_worker`, `test_a003_load_dotenv_once`, `test_a004_no_bare_except`, `test_a005_generator_return`, `test_a006_dependency_direction`, `test_a008_pure_router` | L16–113 | Kiểm thử chính các rule AST Tier A trên đoạn code giả lập | Real (`rules/`) | Đảm bảo bộ linter AST bắt đúng vi phạm |
| 70–71 | `test_tier_b.py`: `test_b007_structured_gating`, `test_b008_no_print` | L12–70 | Kiểm thử rule AST Tier B | Real (`rules/`) | Kiểm bộ linter AST |
| 72 | `test_tier_c.py`: `test_c001_worker_naming` | L12–23 | Kiểm thử rule đặt tên `*Worker` | Real (`rules/`) | Kiểm bộ linter AST |

### 12. `tests/test_tts_and_anime_ui.py` (7 tests)
| # | Test Case | Dòng | Mục tiêu | Dependency (Real / Mock) | Phạm vi được kiểm chứng / Giới hạn |
| :-: | :--- | :---: | :--- | :--- | :--- |
| 73 | `test_sanitizer_latex_frac_alpha_and_citations_urls` | L35–44 | Sanitizer xử lý `\frac`, `\alpha`, URL, citation | Real (`tts_sanitizer.py`) | Pure text |
| 74 | `test_first_clause_split` | L46–50 | Tách mệnh đề đầu phát TTS sớm | Real (`tts_sanitizer.py`) | Pure text |
| 75 | `test_edge_provider_and_vieneu_fallback` | L52–64 | `VieNeuONNXTTSProvider` fallback sang Edge khi thiếu gói | Mock (`patch`) | Không tổng hợp audio thật qua mạng hay ONNX thật |
| 76 | `test_voice_pack_json_roundtrip_and_vad_trim` | L66–82 | Đọc/ghi `voice_pack.json` & trim khoảng lặng WAV | Real WAV + `tempfile` | Chỉ test sóng sin/im lặng nhân tạo |
| 77 | `test_zero_slop_hits` | L84–91 | Quét `styles.py`, `widgets.py`, `spotlight.py` = 0 AI-slop hits | Real (`render_ui_preview.py`) | Kiểm chuỗi tĩnh |
| 78 | `test_five_portrait_states_and_fallback_crest` | L93–98 | `CharacterPortraitWidget` chuyển đủ 5 trạng thái (`idle..insight`) | Real Qt offscreen + `tempfile` | Không kiểm nối signal từ `TTSController` |
| 79 | `test_hide_stops_particle_timer_and_disabled_flag` | L100–112 | `hideEvent()` dừng `ParticleOverlayWidget._timer` | Real Qt offscreen | Chưa kiểm chạy dài hạn trên desktop thật |

### 13. `tests/test_ui_widgets.py` (4 tests)
| # | Test Case | Dòng | Mục tiêu | Dependency (Real / Mock) | Phạm vi được kiểm chứng / Giới hạn |
| :-: | :--- | :---: | :--- | :--- | :--- |
| 80 | `test_voice_visualizer_state` | L23–36 | `VoiceVisualizerWidget` bật/tắt & nhận `set_audio_level` | Real Qt offscreen | Widget đơn lẻ |
| 81 | `test_modern_mic_button` | L38–50 | `ModernMicButton` đổi trạng thái ghi âm | Real Qt offscreen | Widget đơn lẻ |
| 82 | `test_status_header_widget` | L52–61 | `StatusHeaderWidget` đổi badge trạng thái | Real Qt offscreen | Widget đơn lẻ |
| 83 | `test_engine_badge_bar` | L63–75 | `EngineBadgeBar` đổi nhãn nguồn câu trả lời | Real Qt offscreen | Widget đơn lẻ |

### 14. `tests/test_voice_orchestrator_fixes.py` (11 tests)
| # | Test Case | Dòng | Mục tiêu | Dependency (Real / Mock) | Phạm vi được kiểm chứng / Giới hạn |
| :-: | :--- | :---: | :--- | :--- | :--- |
| 84 | `test_vad_mode_creates_live_stt_after_250ms` | L94–111 | `VoiceRecorder` kích hoạt `on_speech_start` sau >=250ms tiếng nói | **Fake VAD** | Không test `PyAudio` + micro thật + `GeminiLiveSTT` WebSocket thật |
| 85 | `test_vad_noise_under_250ms_no_session` | L113–132 | Nhiễu ngắn <250ms không mở session Live STT | **Fake VAD** | Logic đếm frame |
| 86 | `test_hotkey_starts_mic_immediately` | L134–142 | Bấm `toggle_voice_recording()` gọi ngay `start_recording_now()` không chờ greeting | Real `SpotlightWindow` offscreen + **Fake VoiceController** | Không test global keyboard hook Administrator |
| 87 | `test_mic_ignores_first_150ms` | L144–160 | Bỏ qua 150ms khung âm thanh đầu tiên | **Fake VAD** | Logic đếm frame |
| 88 | `test_intercept_fast_no_network` | L162–176 | `intercept_fast()` không gọi `embed_func` | **MagicMock** | Kiểm 0 gọi hàm nhúng |
| 89 | `test_embedding_called_once_per_turn` | L178–199 | `embed_cached()` + `get_cached_vector()` chỉ gọi embed 1 lần | **Stub embedder** | Kiểm cache 1 lượt |
| 90 | `test_fast_track_futures_parallel` | L201–224 | Fast-Track chạy RAG và Web song song bằng `ThreadPoolExecutor` | **Fake RAG + Fake Web (`sleep`) + Fake LLM** | Chứng minh tính song song cục bộ |
| 91 | `test_fast_track_timeout_marks_unavailable` | L226–242 | Fast-Track xử lý timeout RAG không crash | **Fake slow RAG + Fake LLM** | Lưu ý: hàm chỉ log warning & trả `rag_text=""`, không gán `SourceHealth.UNAVAILABLE` vào `WorkingState` |
| 92 | `test_generate_receives_conversation_history` | L244–262 | `_node_generate` truyền `self._memory.get_context_string()` vào LLM | **Fake LLM + Stub Critique** | Chứng minh history được đưa vào prompt |
| 93 | `test_worker_engine_removed` | L264–268 | Không còn class `WorkerEngine` chết trong `orchestrator.py` | Real module inspect | Kiểm dọn dead code |
| 94 | `test_payload_doc_path_exists_after_move` | L270–297 | `InboxWatcher._handle_new_file()` chuyển file sang `02_Knowledge/` trước khi parse | **Patched `parse_document` + Fake HybridRAG** + `tempfile` | Chỉ chứng minh `doc_path` tồn tại; không test `ClaimExtractor` / `ConceptHub` / `ObsidianNoteWriter` |

---

## Phần II — Danh sách Đầy đủ 51 Integration Assertions (`run_tests.py` trong `production_check.py`)

| Nhóm | Số Assertions | Chi tiết các `check()` | Dependency Thực tế | Đánh giá Độ tin cậy Nghiệm thu |
| :--- | :---: | :--- | :--- | :--- |
| **TEST 1: `ConversationMemory`** (L28–55) | **4** | Sliding window cap 5; short text no ellipsis; long text ellipsis; pop oldest | Real `ConversationMemory` | Hợp lệ (unit logic) |
| **TEST 2: `Orchestrator` Models + BUG-9** (L63–96) | **5** | `SelfCritiqueResult.avg_score`; `action=proceed`; slice kết quả web mới; circuit breaker `max_iterations=3`; `_should_search` | Real models & `_should_search` (không chạy `run()`) | Hợp lệ ở mức unit; không kiểm toàn bộ state machine |
| **TEST 3: `SemanticInterceptor`** (L104–160) | **14** | Whisper hallucination; empty input; time query (mode + `:`); date query (mode + `/`); OS youtube; OS vscode; force web (dict + intent); docx export (dict + intent); research query -> router; copy with empty `last_response` | Real `SemanticInterceptor` + real `os_service`/`media_service` (**lưu ý: gọi thật hàm mở YouTube/VSCode hoặc fallback**) | **Cảnh báo:** Khi chạy offline, `embed_func` dùng zero-vector fallback; các nhánh regex kiểm đúng |
| **TEST 4: `HybridRAG` + `QdrantManager`** (L169–221) | **10** | `upsert_chunks` trả 3 UUID len=36; `search` trả kết quả có keys & `0<=score<=1`; BUG-6 entity->chunk mapping (3 checks); BUG-2 `retrieve_context` không crash khi Neo4j rỗng & trả `list` | **Real `qdrant_storage/` trên đĩa** + **Offline DNS fallback trên GeminiEmbedding & VoyageReranker** | **Cảnh báo quan trọng:** (1) Chèn 3 chunk rác `test.pdf` thẳng vào `qdrant_storage/` thật mà không dọn; (2) Offline làm vector = 0 vẫn pass `0<=score<=1` nên **không chứng minh chất lượng truy xuất ngữ nghĩa** |
| **TEST 5: `Parser`** (L232–248) | **4** | `chunk_by_paragraph` trả `list`; đủ keys `text/source/page`; lọc `MIN_CHUNK_CHARS >= 150`; `PPTXParser` có `_client` không có `_model` | Real `parser.py` (chuỗi mẫu in-memory) | Unit logic; không đọc PDF/PPTX thật |
| **TEST 6: `WatchdogListener` structure** (L257–271) | **3** | Không còn `get_event_loop()`; có `CancelledError`; `_handle_new_file` dùng `get_running_loop()` | **Tĩnh (`inspect.getsource`)** | **Chỉ là kiểm tra chuỗi mã nguồn**, không chạy watcher thật |
| **TEST 7: `SpotlightWindow` + Hotkey structure** (L279–304) | **6** | `QMediaPlayer` trong `_setup_tts_player`; `setSource(QUrl())` trong `_cleanup_tts_file`; `stop_listening` + `unhook_all()`; `hotkey_thread` + `stop_listening` trong `_cleanup_components` | **Tĩnh (`inspect.getsource`)** | **Chỉ là kiểm tra chuỗi mã nguồn**, không chạy phát audio/hotkey thật |
| **TEST 8: `main.py` structure** (L313–325) | **3** | `init_database` không trả tuple `(None, ...)`; `main()` không unpack `_, rag = init_database()` | **Tĩnh (`inspect.getsource`)** | **Chỉ là kiểm tra chuỗi mã nguồn** |
| **TEST 9: Vector Pipeline Sprint A** (L333–343) | **2** | `chunk_by_paragraph` ra 2 chunks; `chunks[1]["metadata"]["section_title"] == "Methodology"` | Real `parser.py` (chuỗi mẫu in-memory) | Unit logic |
| **TỔNG `run_tests.py`** | **51** | **51/51 PASSED** | **12/51 là kiểm tra chuỗi source code; 10/51 chạm `qdrant_storage/` thật** | **Không đủ chứng minh Production E2E** |
