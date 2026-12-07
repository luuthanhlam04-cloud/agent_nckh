# FAILURE_MODE_AUDIT — Kiểm toán Chế độ Lỗi, Rủi ro Dữ liệu & Khả năng Phục hồi

> **Phương pháp:** Kiểm tra trực tiếp mã xử lý lỗi, giao dịch (transaction), khóa file và phục hồi sau crash trên source code thực tế (`src/db/`, `src/services/`, `src/utils/`, `src/ui/`, `tools/reindex.py`).  
> **Tiêu chuẩn thiết kế:** Đề xuất tối thiểu phù hợp công cụ cá nhân 1 người chạy trên Windows 11 (tránh distributed 2PC / message broker cồng kềnh).

---

## 1. Dual-Write Qdrant Local + Neo4j Aura (`HybridRAG`, `tools/reindex.py`)

### 1.1. Failure Scenario A — Qdrant ghi thành công nhưng Neo4j rớt mạng / hết quota / lỗi giữa chừng
- **Code xử lý hiện tại:**
  - `src/db/hybrid_rag.py:ingest_document_dual_write()` (L127–L141) gọi `self.qdrant.upsert_chunks(chunks)` trước, sau đó gọi `self._write_physical_tree()` (L143–L201).
  - Trong `_write_physical_tree()`, toàn bộ vòng lặp ghi `:Paper`, `:Section`, `:Chunk` nằm trong `try ... except Exception as e: logger.warning(...)` và trả về `neo4j_nodes` hiện tại (có thể bằng `0` hoặc bị ghi nửa chừng).
- **Giới hạn còn lại:**
  - **Lệch dữ liệu âm thầm (Silent Drift):** Không có bảng hàng đợi đồng bộ bù (`pending_graph_sync`). Khi Neo4j hồi phục, các chunk đã có trong Qdrant sẽ vĩnh viễn thiếu node/edge trên Neo4j cho đến khi người dùng tự chạy `tools/reindex.py --confirm`.
  - **Không có idempotency ở cấp chunk ID của Qdrant:** `qdrant_manager.py:upsert_chunks()` sinh UUID ngẫu nhiên mỗi lần nạp lại cùng 1 file (trừ khi xóa collection), có thể tạo chunk trùng nếu một tài liệu bị nạp 2 lần.
  - **Chưa xác minh trên Neo4j Aura thật:** Quá trình phục hồi sau ngắt kết nối TCP giữa chừng chưa được test ngoài sandbox.
- **Đề xuất tối thiểu:**
  1. Thêm bảng `pending_graph_sync(doc_path, status, payload_json, attempts, updated_at)` trong `SQLiteMemoryStore`. Khi `_write_physical_tree()` thất bại hoặc trả `neo4j_nodes == 0`, ghi hàng đợi `PENDING` và tự retry khi khởi động `main.py` hoặc sau mỗi lần ingest thành công.
  2. Dùng deterministic UUIDv5 từ `(paper_id, chunk_index, content_hash)` cho `QdrantManager.upsert_chunks()` để nạp lại cùng file không sinh bản sao.

### 1.2. Failure Scenario B — Crash giữa chừng khi chạy `tools/reindex.py --confirm`
- **Code xử lý hiện tại:**
  - `tools/reindex.py:run_reindex()` (L44–L80) yêu cầu `--confirm`, gọi `backup_qdrant_storage(QDRANT_PATH)` tạo bản sao `qdrant_storage_backup_<timestamp>`, sau đó `shutil.rmtree(QDRANT_PATH)` (L60) và nạp từng file trong `02_Knowledge/`.
- **Giới hạn còn lại:**
  - Nếu crash ở file thứ 3/10: `qdrant_storage/` chỉ chứa dữ liệu dở dang 2 file, không có lệnh/hướng dẫn tự rollback từ `backup_dir`; đồng thời **Neo4j không được dọn node mồ côi cũ**, khiến `qdrant_id` trên các `:Chunk` cũ ở Neo4j trỏ tới UUID không còn tồn tại trong Qdrant mới!
  - `SUPPORTED_EXTS` trong `tools/reindex.py` (L20) thiếu `.pptx` và `.md` so với `watchdog_listener.py`.
- **Đề xuất tối thiểu:**
  1. Xây dựng collection tạm (`qdrant_storage_new/`) rồi đổi tên thư mục sau khi nạp xong tất cả file (giữ `qdrant_storage/` cũ nguyên vẹn nếu crash giữa chừng).
  2. Ghi nhận `document_version` / xóa `:Chunk` cũ của cùng `Paper` trên Neo4j trước khi ghi cây mới (hoặc chạy cleanup node mồ côi cuối `reindex`).

---

## 2. Đồng bộ Hai Chiều `ProfileSyncService` (`User_Profile.md` ↔ SQLite)

### 2.1. Failure Scenario A — Người dùng sửa `User_Profile.md` trong khi `sync()` đang chạy (hoặc 2 phía cùng sửa đồng thời)
- **Code xử lý hiện tại:**
  - `src/services/profile_sync.py:sync()` (L206–L227):
    1. Đọc `mtime_ns = stat_before.st_mtime_ns` và nội dung `raw`.
    2. Gọi `_apply_parsed_changes()` (L152–L204) — mỗi lệnh `upsert_trait()`, `promote_pending_trait()`, `mark_tombstone()` gọi `self._conn.commit()` **ngay lập tức** vào SQLite (`src/db/memory_store.py`).
    3. Sau đó mới gọi `_atomic_write_if_unchanged(rendered, expected_mtime_ns=mtime_ns)` (L140–L150) dùng `os.replace()`.
- **Giới hạn còn lại:**
  - **Bất nhất một nửa khi xung đột `mtime_ns`:** Nếu người dùng lưu file ở bước 2.5, bước 3 hủy ghi Markdown (`aborted_mtime_conflict=True`), nhưng SQLite **đã commit toàn bộ thay đổi từ bản đọc cũ** (bao gồm cả `mark_tombstone()` nếu user chưa kịp lưu dòng mới).
  - **Không có single transaction SQLite** cho toàn bộ 1 lượt `_apply_parsed_changes()`: nếu process crash giữa vòng lặp (L161–L203), SQLite giữ trạng thái nửa chừng.
  - **Xung đột sửa 2 phía (SQLite thay đổi từ lệnh thoại `memory_crud` + user sửa tay cùng `mem_id` trên Obsidian):** Lượt `sync()` luôn coi Markdown là nguồn đúng hơn (`existing.statement != item["statement"]` → ghi đè SQLite thành bản Markdown), âm thầm mất cập nhật từ phía thoại nếu chưa kịp render ra file trước khi user mở file.
- **Đề xuất tối thiểu:**
  1. Gom toàn bộ `_apply_parsed_changes()` vào 1 SQLite transaction (`with self._conn:`) và kiểm tra lại `mtime_ns` ngay trước khi commit.
  2. Nếu phát hiện `aborted_mtime_conflict=True`, không bỏ quên thay đổi mà lập lịch chạy lại `sync()` sau 500ms; nếu có xung đột cùng `memory_id` giữa SQLite mới hơn và Markdown mới hơn, ghi thêm chú thích `<!-- conflict: ... -->` hoặc lưu bản phụ `User_Profile.conflict.md` để người dùng quyết định.

### 2.2. Failure Scenario B — Crash sau khi SQLite commit thành công nhưng trước `os.replace()` Markdown
- **Code xử lý hiện tại:** File tạm `.User_Profile.md.tmp` có thể sót lại trên đĩa; `User_Profile.md` giữ bản cũ chưa phản ánh DB.
- **Giới hạn còn lại:** Lần khởi động sau `main.py` gọi `profile_sync.sync()` đọc `User_Profile.md` (bản cũ) → **dòng mới thêm bằng lệnh thoại `memory_crud` chưa kịp ghi ra Markdown sẽ bị `_apply_parsed_changes()` (L194–L197) coi là "bị xóa trên Markdown" và đánh dấu `tombstone`!** Đây là lỗi logic nghiêm trọng khi mất điện ngay sau lệnh `memory_crud`.
- **Đề xuất tối thiểu:** Lưu `last_synced_hash` (hoặc `synced_to_md` flag) cho từng trait trong SQLite. Chỉ đánh dấu `tombstone` khi một trait **đã từng được xuất ra Markdown (`synced_to_md = 1`)** mà nay biến mất khỏi file; trait vừa tạo từ voice (`synced_to_md = 0`) phải được render ra Markdown trước khi xóa mềm.

---

## 3. Side-Effect Idempotency & Reconciliation (`workspace_service.py` — Google Calendar)

### 3.1. Failure Scenario A — Crash sau khi Google Calendar tạo event nhưng trước khi SQLite ghi `COMPLETED`
- **Code xử lý hiện tại:**
  - `src/services/daily/workspace_service.py:create_calendar_event()` (L114–L173):
    1. Chặn `request_origin == "system"` (L122).
    2. Kiểm tra `memory_store.get_side_effect(dedup_key)` (L138–L152). Nếu `COMPLETED` → trả luôn kết quả cũ. Nếu `PENDING` → gọi `_reconcile_orphan_pending(service, parsed, start_dt)` (L95–L111) truy vấn Google Calendar `events().list()` trong khung `±30 phút` để tìm sự kiện cùng tiêu đề và cập nhật `COMPLETED`.
    3. Ghi `record_side_effect_pending()` (L155) **trước** khi gọi `service.events().insert()`.
- **Giới hạn còn lại:**
  - **Lệch múi giờ cứng (`+07:00`):** `_reconcile_orphan_pending()` (L99–L100) ghép cứng `"+07:00"`. (Phù hợp Việt Nam nhưng nên dùng timezone cấu hình/local).
  - **Không đánh dấu `FAILED` nếu Google API ném lỗi mạng/403 trước khi tạo event:** Bản ghi giữ nguyên `PENDING`; lần sau chạy lại sẽ gọi `_reconcile_orphan_pending()` (tốn 1 API list, tìm không thấy rồi tạo mới — an toàn không trùng nhưng cần xác minh trên Google API thật).
  - **Lệch `dedup_key` nếu LLM trích xuất lại tiêu đề khác chữ:** `_extract_event_info()` chạy Gemini với `temperature=0.0`, nhưng nếu người dùng diễn đạt lại khác một từ (*"Họp nhóm AI"* vs *"Họp nhóm nghiên cứu AI"*), `dedup_key` SHA1 sẽ khác nhau và tạo 2 sự kiện.
  - **Chưa xác minh với OAuth2 & Google Calendar API thật:** Test hiện tại (`test_planner_coanalyst_crosspaper.py` L73–L135) dùng Fake Calendar Service.
- **Đề xuất tối thiểu:**
  1. Khi `service.events().insert()` ném exception rõ ràng kiểu lỗi xác thực/4xx (chắc chắn chưa tạo), cập nhật trạng thái `FAILED` vào ledger để tránh orphan `PENDING` giả.
  2. Trong `_reconcile_orphan_pending()`, mở rộng khớp gần đúng tiêu đề (`SequenceMatcher >= 0.85` cùng giờ bắt đầu) để chống trùng khi diễn đạt lệch nhẹ.

---

## 4. `InboxWatcher` (`src/utils/watchdog_listener.py`)

### 4.1. Failure Scenario A — Di chuyển file sang `02_Knowledge/` nhưng Parse hoặc Ingest thất bại
- **Code xử lý hiện tại:**
  - `_handle_new_file()` (L210–L236) gọi `final_path = self._move_to_final_knowledge_path(file_path)` (L219) trước khi gọi `parse_document(final_path)` (L223) và `_ingest_chunks_sync(chunks)` (L234). Mọi exception chỉ được ghi `logger.error(...)` (L236).
- **Giới hạn còn lại:**
  - **File bị "mắc kẹt im lặng":** Nếu PDF bị mã hóa/lỗi font hoặc parse trả về `[]`, file vẫn nằm trong `02_Knowledge/` như thể đã xử lý xong; người dùng không biết file chưa vào Qdrant/Neo4j và không có cơ chế retry.
- **Đề xuất tối thiểu:** Nếu `chunks` rỗng hoặc parse lỗi, tạo file cảnh báo nhẹ hoặc chuyển file lỗi sang `01_Inbox/_failed/` kèm log lý do rõ ràng (hoặc ghi trạng thái `FAILED` vào SQLite ingestion log).

### 4.2. Failure Scenario B — Trùng tên file, sự kiện lặp từ Windows `watchdog`, và nhầm thư mục `00_Cognitive_Profile/`
- **Code xử lý hiện tại:**
  - Trùng tên file: `_move_to_final_knowledge_path()` (L187–L191) tự thêm hậu tố `_YYYYMMDD_HHMMSS` — xử lý tốt, không ghi đè file cũ.
  - Sự kiện lặp: `InboxEventHandler._handle_event()` (L58–L62) debounce `2.0s` theo `abs_norm`.
  - Theo dõi thư mục hồ sơ: `InboxWatcher.start()` (L137–L138) gắn **cùng 1 `InboxEventHandler`** cho cả `01_Inbox/` và `00_Cognitive_Profile/`.
- **Giới hạn còn lại:**
  - **Lỗi rò rỉ thư mục (Bug thật phát hiện từ code):** Vì `.md` thuộc `SUPPORTED_EXTENSIONS` (L22), nếu người dùng tạo bất kỳ file `.md` nào khác trong `00_Cognitive_Profile/` (ví dụ `Notes.md` hoặc `User_Profile.conflict.md`), `InboxEventHandler._handle_event()` (L64–L78) thấy `abs_norm != self._profile_path` và `.md in SUPPORTED_EXTENSIONS` → **sẽ tự động nhặt file đó từ `00_Cognitive_Profile/` và di chuyển sang `02_Knowledge/`!**
  - **Debounce 2s cho file lớn copy chậm:** Nếu file PDF nặng mất >2s để copy từ trình duyệt, sự kiện `on_modified` thứ hai sau 2s có thể đưa cùng 1 file vào `_queue` lần 2; lần 2 sẽ fail ở `shutil.move` vì file đã bị lần 1 di chuyển (chỉ log lỗi, không crash nhưng bẩn log).
- **Đề xuất tối thiểu:**
  1. Tách riêng `ProfileEventHandler` cho `00_Cognitive_Profile/` (hoặc kiểm tra `file_path.parent == Path(self.inbox_path)` trước khi enqueue tài liệu vào `_queue`).
  2. Kiểm tra `path.exists()` ngay đầu `_handle_new_file()` sau khi lấy ra khỏi queue để bỏ qua sự kiện lặp sạch sẽ.

---

## 5. Voice Runtime, `MemoryConsolidator` & Crash Recovery Khác

### 5.1. `VoiceController` + `GeminiLiveSTT` (`src/ui/voice_controller.py`, `src/ui/voice_engine.py`)
- **Code xử lý hiện tại:**
  - `VoiceRecorder._process_vad_frame()` (L194–L230) bỏ qua 150ms đầu, xác nhận >=250ms tiếng nói → gọi `_on_speech_start()` (mở `GeminiLiveSTT` trong `VoiceController._open_live_stream()`) và phát lại toàn bộ `self._pre_buffer` vào `self._on_chunk`.
  - Nếu `_open_live_stream()` lỗi → fallback về batch STT (`self._live_stt = None`).
- **Giới hạn còn lại:**
  - `_open_live_stream()` chạy trực tiếp trên **luồng thu âm PyAudio** (`_record_thread`) trong lúc đang đọc frame 30ms; nếu khởi tạo kết nối WebSocket chậm/timeout, có thể gây tràn buffer PyAudio (`IOError: Input overflowed`) và mất khung âm thanh giữa câu.
  - `VoiceController.cleanup()` (L179) dùng `self._voice_worker.terminate()` nếu chờ quá 500ms (hard-kill thread Python có thể giữ lock).
  - **Chưa xác minh trên micro & mạng thật:** Chưa đo hành vi khi rớt Wi-Fi giữa lúc nói, rút micro đột ngột hoặc chạy liên tục >1 giờ.
- **Đề xuất tối thiểu:** Đẩy việc mở kết nối WebSocket `GeminiLiveSTT` sang thread nền riêng (với hàng đợi `queue.Queue` không chặn luồng đọc PyAudio), và đặt timeout kết nối WebSocket rõ ràng (`<= 3s`) để fallback nhanh sang batch STT.

### 5.2. `MemoryConsolidator` (`src/services/memory_consolidator.py`)
- **Code xử lý hiện tại:** Lưu `.consolidation_state` bằng `open(..., "w")` không nguyên tử (L55); chạy catchup sau boot 2 giây qua `QTimer.singleShot(2000, ...)` trên Main Thread của `main.py` (L259)!
- **Giới hạn còn lại:**
  - **Rủi ro đóng băng UI (Main Thread Violation gián tiếp):** Trong `main.py` L259: `QTimer.singleShot(2000, lambda: consolidator.check_and_catchup())` chạy **ngay trên Main Thread PyQt6**! Nếu hôm qua tắt máy trước 0:00, `check_and_catchup()` sẽ gọi `run_consolidation()` → `_reduce_with_gemini()` (**gọi HTTP đồng bộ sang Gemini API trên Main Thread!**), gây đơ toàn bộ HUD vài giây sau khi khởi động 2 giây!
  - `propose_traits()` không kiểm tra ngữ cảnh/nguồn độc lập (chỉ đếm ngày lịch) và chưa được gọi từ `run_consolidation()`.
- **Đề xuất tối thiểu:** Chạy `consolidator.check_and_catchup()` trong `threading.Thread(daemon=True)` thay vì gọi trực tiếp từ `QTimer` trên Main Thread; ghi `.consolidation_state` bằng `tmp + os.replace()`.

### 5.3. `DocxExporter` (`src/services/docx_exporter.py`)
- **Code xử lý hiện tại:** Đã ghi qua `.tmp.docx` rồi `os.replace()` và dọn `.tmp.docx` trong `except` (đã test bằng crash simulation ở `test_docx_atomic_on_crash`).
- **Giới hạn còn lại:** Chưa xác minh khi file `.docx` đích đang bị Microsoft Word mở khóa (Windows `PermissionError` trên `os.replace()`).
- **Đề xuất tối thiểu:** Nếu `os.replace()` gặp `PermissionError`, tự lưu sang tên có hậu tố timestamp `_YYYYMMDD_HHMMSS.docx` và thông báo rõ cho người dùng.
