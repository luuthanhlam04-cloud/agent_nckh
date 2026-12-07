---
name: atomic-commit-vn
description: >-
  Vietnamese atomic commit workflow for Digital Scholar (agent_nckh): splits
  changes by architectural layer and dependency order, enforces pre-commit
  verification gates, and guards against committing secrets or runtime files.
  Do NOT use for running tests or debugging failures alone — pair with
  scholar-debug-verify before committing. Trigger phrases: "commit", "atomic
  commit", "push code", "quy tắc commit", "tách commit".
---

# Quy trình Commit Nguyên Tử Tự Nhiên (Digital Scholar)

Mặc định áp dụng **1 chế độ duy nhất**: xong mảnh nào sạch lỗi thì **tự động commit ngay** mảnh đó theo văn phong tiếng Việt tự nhiên — **không tự `git push`** nếu người dùng chưa yêu cầu.

## 1. Văn phong Commit Message

- **Không dùng tiền tố công nghiệp** (`feat(...):`, `fix(...):`, `chore(...):`, `refactor(...):`, `style(...):`) trừ khi người dùng yêu cầu riêng.
- **Mở đầu bằng động từ tiếng Việt tự nhiên (chữ thường):** `thêm`, `sửa`, `tạo`, `dựng`, `triển khai`, `cập nhật`, `bổ sung`, `hoàn thiện`, `tách`, `tối ưu`, `dọn`, `xóa`.
- **Cân bằng tiếng Việt – thuật ngữ kỹ thuật:** tiếng Việt có dấu tự nhiên, giữ nguyên từ chuyên ngành quen dùng (`Qdrant`, `Neo4j`, `PyQt6`, `SQLite`, `HybridRAG`, `Obsidian`, `TTS`, `STT`, `DI`, `ADR`, `eval`, `test`, `README`), không lạm dụng tiếng Anh nhưng không dịch gượng.
- **Gọn, đúng trọng tâm:** 1 dòng duy nhất (~45–80 ký tự), không dấu chấm cuối câu, không emoji.

**Mẫu chuẩn cho Digital Scholar:**
- `cập nhật cấu hình, domain contracts và tiện ích nền tảng`
- `triển khai parser thác định dạng, kiểm chứng trích dẫn và trích xuất claim`
- `tách tầng lưu trữ Qdrant, Neo4j, SQLite và bổ sung TTS providers`
- `hoàn thiện dịch vụ đồng phân tích, đối chiếu bài báo và đồng bộ hồ sơ`
- `tách controller giọng nói, nâng cấp giao diện Spotlight và nối DI ở main`
- `bổ sung bộ kiểm thử unit, E2E, dữ liệu eval và công cụ vận hành`
- `thêm bộ skill dự án, atomic-commit-vn, ADR và tài liệu kiểm toán`

## 2. Cổng Kiểm Định Trước Khi Commit (Bắt buộc)

Theo Hiến pháp `AGENTS.md` (Luật Sắt #7), trước khi commit **phải** chạy và đạt `0 FAIL`:

```powershell
.\venv\Scripts\python.exe .agents\skills\scholar-debug-verify\scripts\verify_gate.py
```

Nếu có sửa `.agents/` hoặc `AGENTS.md`, chạy thêm bộ kiểm tra skill (`0 Errors | 0 Warnings`):

```powershell
.\venv\Scripts\python.exe .agents\skills\scholar-skill-maintainer\scripts\audit_skills.py
```

## 3. Quy trình Tách & Thực Thi Commit Theo Tầng

1. **Khi đang code tính năng mới (commit cuốn chiếu):**
   - Chia theo thứ tự phụ thuộc tầng kiến trúc: `config/contracts` → `parser/core` → `db/infrastructure` → `services/orchestrator` → `ui/voice/main` → `tools/eval/tests` → `skills/ADR/docs`.
   - Kiểm tra sạch lỗi rồi `git add -- <đúng các file của mảnh>` và `git commit -m "<message>"`.
2. **Khi working tree đã có sẵn nhiều file chưa commit:**
   - Chạy `git status -u --short` và gom file theo đúng thứ tự phụ thuộc để mọi commit trung gian đều import/build sạch (hỗ trợ `git bisect`).
   - Thực thi lần lượt từng cặp `git add` + `git commit` (phủ đủ 100% file, bao gồm cả file `D` deleted).
3. **Báo cáo cuối cùng:**
   - Chạy `git status -u --short` và `git log --oneline -n 10` để xác nhận working tree sạch.

## 4. Quy tắc An Toàn Git & Windows PowerShell 5.1

- **Tuyệt đối không tự `git push`** nếu người dùng chưa yêu cầu đẩy lên remote.
- **Tôn trọng ngoại lệ từng lần:** nếu người dùng dặn *"chưa commit / chỉ in lệnh"* thì chỉ xuất lệnh PowerShell 5.1 (dùng `;`, tuyệt đối không dùng `&&`).
- **Được phép commit `AGENTS.md` và `.agents/`** vì đây là tài liệu & skill chuẩn của dự án `agent_nckh`.
- **Cấm tuyệt đối `git add`** file bí mật hoặc file runtime/cục bộ: `.env`, `token.json`, `credentials.json`, `qdrant_storage/`, `qdrant_staging/`, `*.db`, `*.sqlite*`, `agent.log`, `.consolidation_state`, `venv/`.
