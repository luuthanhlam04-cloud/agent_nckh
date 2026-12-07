"""
watchdog_listener.py — Tiến trình Giám sát Hộp thư Tài liệu (01_Inbox/) & Hồ sơ Obsidian.
Layer 0 thuần khiết: di chuyển sang 02_Knowledge/ trước khi parse, kiểm Parse Quality Gate,
cách ly file lỗi sang 01_Inbox/_failed/, chỉ nhận file nằm trực tiếp trong 01_Inbox/.
"""
import asyncio
import logging
import os
import shutil
import threading
import time
from datetime import datetime as _dt
from pathlib import Path
from typing import Any, Callable, Optional

from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer

logger = logging.getLogger("WatchdogListener")

SUPPORTED_EXTENSIONS = {".pdf", ".pptx", ".ppt", ".docx", ".txt", ".md", ".html", ".htm"}


class InboxEventHandler(FileSystemEventHandler):
    """Lắng nghe 01_Inbox/ (chỉ file trực tiếp trong inbox) và User_Profile.md với Debounce 2s."""

    def __init__(
        self,
        queue: asyncio.Queue,
        loop: asyncio.AbstractEventLoop,
        inbox_path: str = "",
        profile_path: Optional[str] = None,
        on_profile_changed: Optional[Callable[[], None]] = None,
    ) -> None:
        super().__init__()
        self._queue = queue
        self._loop = loop
        self._inbox_dir_norm = os.path.normcase(os.path.abspath(inbox_path)) if inbox_path else ""
        self._profile_path = os.path.normcase(os.path.abspath(profile_path)) if profile_path else ""
        self._on_profile_changed = on_profile_changed
        self._debounce_dict: dict[str, float] = {}

    def on_created(self, event: FileSystemEvent) -> None:
        """Xử lý sự kiện tạo file mới."""
        self._handle_event(event)

    def on_modified(self, event: FileSystemEvent) -> None:
        """Xử lý sự kiện chỉnh sửa file."""
        self._handle_event(event)

    def _handle_event(self, event: FileSystemEvent) -> None:
        if event.is_directory:
            return
        file_path = Path(event.src_path)
        if file_path.name.startswith(".") or file_path.name.startswith("~$"):
            return

        abs_norm = os.path.normcase(os.path.abspath(str(file_path)))
        now = time.time()
        if now - self._debounce_dict.get(abs_norm, 0.0) < 2.0:
            return
        self._debounce_dict[abs_norm] = now

        if self._profile_path and abs_norm == self._profile_path:
            if self._on_profile_changed:
                logger.info("[Watchdog] Phát hiện thay đổi trên User_Profile.md (Debounced).")
                self._on_profile_changed()
            return

        parent_norm = os.path.normcase(os.path.abspath(str(file_path.parent)))
        if self._inbox_dir_norm and parent_norm != self._inbox_dir_norm:
            return

        if file_path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            return
        if len(self._debounce_dict) > 100:
            oldest = sorted(self._debounce_dict, key=lambda k: self._debounce_dict[k])[:50]
            for k in oldest:
                del self._debounce_dict[k]

        logger.info("[Watchdog] Phát hiện tài liệu mới trong Inbox: %s", file_path.name)
        asyncio.run_coroutine_threadsafe(self._queue.put(str(file_path)), self._loop)


class InboxWatcher:
    """Kết hợp watchdog Observer + asyncio Worker để nạp tài liệu an toàn."""

    def __init__(
        self,
        inbox_path: str,
        knowledge_path: str,
        hybrid_rag: Any = None,
        llm_client: Any = None,
        profile_path: Optional[str] = None,
        on_profile_changed: Optional[Callable[[], None]] = None,
        on_document_ingested: Optional[Callable[[str, list, Any], Any]] = None,
    ) -> None:
        self.inbox_path = inbox_path
        self.knowledge_path = knowledge_path
        self.failed_path = os.path.join(inbox_path, "_failed")
        self._hybrid_rag = hybrid_rag
        self._llm_client = llm_client
        self._profile_path = profile_path
        self._on_profile_changed = on_profile_changed
        self._on_document_ingested = on_document_ingested

        os.makedirs(inbox_path, exist_ok=True)
        os.makedirs(knowledge_path, exist_ok=True)
        os.makedirs(self.failed_path, exist_ok=True)

        self._queue: Optional[asyncio.Queue] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._observer: Optional[Observer] = None
        self._worker_thread: Optional[threading.Thread] = None
        self._running = False
        self._loop_ready = threading.Event()

    def set_hybrid_rag(self, hybrid_rag: Any) -> None:
        """Inject HybridRAG instance sau khi khởi tạo."""
        self._hybrid_rag = hybrid_rag

    def start(self) -> None:
        """Khởi động asyncio loop và watchdog Observer."""
        self._running = True
        self._loop = asyncio.new_event_loop()
        self._loop_ready.clear()

        self._worker_thread = threading.Thread(
            target=self._run_async_loop, name="InboxWorker", daemon=True
        )
        self._worker_thread.start()

        if not self._loop_ready.wait(timeout=5.0):
            logger.error("[Watchdog] Worker loop không khởi động được trong 5s!")
            return

        handler = InboxEventHandler(
            queue=self._queue,
            loop=self._loop,
            inbox_path=self.inbox_path,
            profile_path=self._profile_path,
            on_profile_changed=self._on_profile_changed,
        )
        self._observer = Observer()
        self._observer.schedule(handler, path=self.inbox_path, recursive=False)
        if self._profile_path and os.path.isdir(os.path.dirname(self._profile_path)):
            self._observer.schedule(handler, path=os.path.dirname(self._profile_path), recursive=False)
        self._observer.start()
        logger.info("[Watchdog] Đang giám sát thư mục: %s", self.inbox_path)

    def stop(self) -> None:
        """Dừng watchdog Observer và dọn tài nguyên."""
        self._running = False
        if self._observer:
            self._observer.stop()
            self._observer.join()
        logger.info("[Watchdog] Đã dừng hệ thống giám sát.")

    def _run_async_loop(self) -> None:
        asyncio.set_event_loop(self._loop)
        self._queue = asyncio.Queue()
        self._loop_ready.set()
        self._loop.run_until_complete(self._process_queue())

    async def _process_queue(self) -> None:
        logger.info("[Watchdog] Worker Queue đang lắng nghe...")
        while self._running:
            try:
                file_path = await asyncio.wait_for(self._queue.get(), timeout=1.0)
                await self._handle_new_file(file_path)
                self._queue.task_done()
            except asyncio.TimeoutError:
                continue
            except asyncio.CancelledError:
                logger.info("[Watchdog] Queue worker bị hủy, dừng sạch.")
                break
            except Exception as e:
                logger.error("[Watchdog] Lỗi trong process_queue: %s", e, exc_info=True)

    async def _wait_for_file_stable(self, path: Path) -> bool:
        prev_size = -1
        for _ in range(12):
            await asyncio.sleep(0.5)
            if not path.exists():
                continue
            curr_size = path.stat().st_size
            if curr_size > 0 and curr_size == prev_size:
                return True
            prev_size = curr_size
        return False

    def _move_to_final_knowledge_path(self, src_path: str) -> str:
        """Di chuyển file sang 02_Knowledge/ trước khi parse để mọi chunk giữ đường dẫn vĩnh viễn."""
        src = Path(src_path)
        dest_path = os.path.join(self.knowledge_path, src.name)
        if os.path.exists(dest_path):
            stem, ext = os.path.splitext(src.name)
            ts = _dt.now().strftime("%Y%m%d_%H%M%S")
            dest_path = os.path.join(self.knowledge_path, f"{stem}_{ts}{ext}")
            logger.warning("[Watchdog] File trùng tên, đổi thành: %s", os.path.basename(dest_path))
        if os.path.abspath(src_path) != os.path.abspath(dest_path):
            shutil.move(src_path, dest_path)
        return dest_path

    def _quarantine_failed_file(self, src_path: str, reason: str) -> str:
        """Chuyển file parse lỗi sang 01_Inbox/_failed/ kèm file `.error.log`."""
        os.makedirs(self.failed_path, exist_ok=True)
        src = Path(src_path)
        dest = os.path.join(self.failed_path, src.name)
        if os.path.exists(dest):
            stem, ext = os.path.splitext(src.name)
            dest = os.path.join(self.failed_path, f"{stem}_{_dt.now().strftime('%H%M%S')}{ext}")
        if os.path.exists(src_path):
            shutil.move(src_path, dest)
        Path(f"{dest}.error.log").write_text(f"[{_dt.now().isoformat()}] {reason}\n", encoding="utf-8")
        logger.warning("[Watchdog] Cách ly tài liệu lỗi -> %s (%s)", dest, reason)
        return dest

    def _ingest_chunks_sync(self, chunks: list) -> None:
        if not self._hybrid_rag:
            logger.warning("[Watchdog] HybridRAG chưa được inject — bỏ qua lưu DB.")
            return
        if hasattr(self._hybrid_rag, "ingest_document_dual_write"):
            res = self._hybrid_rag.ingest_document_dual_write(chunks)
            logger.info(
                "[Watchdog] Nạp Dual-Write (%s Qdrant, %s Neo4j, %s).",
                res.get("chunks_stored", len(chunks)),
                res.get("neo4j_nodes", 0),
                res.get("neo4j_status", "UNKNOWN"),
            )
        else:
            self._hybrid_rag.qdrant.upsert_chunks(chunks)

    async def _handle_new_file(self, file_path: str) -> None:
        """Verify -> Move -> Parse + Quality Gate -> Quarantine nếu lỗi -> Layer 2 Ingestion."""
        path = Path(file_path)
        if not path.exists():
            logger.debug("[Watchdog] Bỏ qua sự kiện trùng cho file đã xử lý: %s", path.name)
            return
        logger.info("[Watchdog] Bắt đầu xử lý: %s", path.name)
        final_path = file_path
        try:
            if not await self._wait_for_file_stable(path):
                logger.warning("[Watchdog] File '%s' không ổn định sau 6s.", path.name)
                return

            final_path = self._move_to_final_knowledge_path(file_path)
            from src.shared.rag_config import get_rag_config
            from src.utils.parser import parse_with_quality_gate

            loop = asyncio.get_running_loop()
            chunks, report = await loop.run_in_executor(None, parse_with_quality_gate, final_path)
            min_clean = get_rag_config().parse_gate.min_clean_ratio
            if not chunks or report.char_clean_ratio < min_clean:
                reason = "; ".join(report.warnings) if report.warnings else "0 chunks / garbled text"
                await loop.run_in_executor(None, self._quarantine_failed_file, final_path, reason)
                return

            for c in chunks:
                c["source"] = final_path
                meta = c.setdefault("metadata", {})
                meta["doc_path"] = final_path

            if self._on_document_ingested is not None:
                await loop.run_in_executor(None, self._on_document_ingested, final_path, chunks, report)
            else:
                await loop.run_in_executor(None, self._save_markdown, final_path, chunks)
                await loop.run_in_executor(None, self._ingest_chunks_sync, chunks)
        except Exception as e:
            logger.error("[Watchdog] Lỗi xử lý file '%s': %s", path.name, e, exc_info=True)
            if os.path.exists(final_path):
                self._quarantine_failed_file(final_path, str(e))

    def _save_markdown(self, file_path: str, chunks: list) -> str:
        stem = Path(file_path).stem
        md_path = os.path.join(self.knowledge_path, f"{stem}.md")
        ext = Path(file_path).suffix.lower()
        with open(md_path, "w", encoding="utf-8") as f:
            f.write(f"# {stem}\n<!-- Source: {Path(file_path).name} -->\n\n")
            for chunk in chunks:
                label = "Page" if ext == ".pdf" else "Slide"
                f.write(f"<!-- {label} {chunk.get('page', 0)} -->\n{chunk.get('text', '')}\n\n---\n\n")
        return md_path


def start_watcher(
    vault_path: str,
    hybrid_rag: Any = None,
    llm_client: Any = None,
    profile_path: Optional[str] = None,
    on_profile_changed: Optional[Callable[[], None]] = None,
    on_document_ingested: Optional[Callable[[str, list, Any], Any]] = None,
) -> InboxWatcher:
    """Khởi động InboxWatcher và trả về instance để main.py quản lý vòng đời."""
    watcher = InboxWatcher(
        inbox_path=os.path.join(vault_path, "01_Inbox"),
        knowledge_path=os.path.join(vault_path, "02_Knowledge"),
        hybrid_rag=hybrid_rag,
        llm_client=llm_client,
        profile_path=profile_path,
        on_profile_changed=on_profile_changed,
        on_document_ingested=on_document_ingested,
    )
    watcher.start()
    return watcher
