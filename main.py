"""
main.py - Điểm khởi chạy Background Daemon & Composition Root (Digital Scholar V7.0-RC).
Thực hiện Dependency Injection (DI) cho toàn bộ Layer 2/3/4 qua các hàm helper gọn nhẹ.
"""

import functools
import gc
import logging
import os
import signal
import sys
import threading
from pathlib import Path
from typing import Any, Callable, Dict, Generator, Optional

from dotenv import load_dotenv

load_dotenv()  # Nạp .env TRƯỚC khi import các module nội bộ (Rule A003)

if sys.stdout.encoding != "utf-8":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception as exc:
        _ = exc

from src.shared.logging_setup import (
    close_native_crash_log,
    enable_native_crash_log,
    install_exception_hooks,
    install_qt_message_handler,
    setup_logging,
)

setup_logging(enable_crash_log=False)
install_exception_hooks()
logger = logging.getLogger("Main")

from src.shared.settings import validate

try:
    validate()
except Exception as exc:
    logger.critical("[Main] Cấu hình .env không hợp lệ: %s", exc, exc_info=True)
    raise

from src.shared.config import (
    FAST_LLM_MODEL,
    GEMINI_API_KEY,
    NEO4J_URI,
    OBSIDIAN_VAULT_PATH,
)

VAULT_PATH: str = OBSIDIAN_VAULT_PATH or r"C:\Users\luuth\Documents\NCKH\Data"


def init_database() -> Any:
    """Khởi tạo HybridRAG (Qdrant + Neo4j) và trả về instance trực tiếp."""
    from src.db.hybrid_rag import HybridRAG

    if not NEO4J_URI or "dien" in NEO4J_URI.lower():
        logger.warning(
            "[Main] NEO4J_URI chưa cấu hình trong .env; dùng Qdrant và bỏ qua Neo4j."
        )
        return HybridRAG()

    try:
        rag = HybridRAG()
        logger.info("[Main] HybridRAG (Qdrant + Neo4j) đã sẵn sàng.")
        return rag
    except Exception as exc:
        logger.error("[Main] Lỗi khởi tạo HybridRAG: %s", exc, exc_info=True)
        return None


def init_watcher(
    hybrid_rag: Any,
    llm_client: Any = None,
    profile_path: Optional[str] = None,
    on_profile_changed: Optional[Callable[[], None]] = None,
    on_document_ingested: Optional[Callable[[str, list, Any], Any]] = None,
) -> Any:
    """Khởi động InboxWatcher theo dõi 01_Inbox/ và User_Profile.md."""
    from src.utils.watchdog_listener import start_watcher

    watcher = start_watcher(
        vault_path=VAULT_PATH,
        hybrid_rag=hybrid_rag,
        llm_client=llm_client,
        profile_path=profile_path,
        on_profile_changed=on_profile_changed,
        on_document_ingested=on_document_ingested,
    )
    logger.info("[Main] InboxWatcher đang giám sát: %s/01_Inbox", VAULT_PATH)
    return watcher


def init_core_ai(hybrid_rag: Any) -> tuple[Any, Any]:
    """Khởi tạo ConversationMemory + ReActOrchestrator (backward-compat helper)."""
    from src.core.conversation_memory import ConversationMemory
    from src.core.orchestrator import ReActOrchestrator
    from src.infrastructure.llm.failover_client import FailoverLLMClient
    from src.infrastructure.llm.gemini_client import GeminiLLMClient
    from src.infrastructure.llm.openrouter_client import OpenRouterLLMClient

    memory = ConversationMemory()
    fast_worker = GeminiLLMClient(model=FAST_LLM_MODEL)
    deep_worker = FailoverLLMClient(primary=OpenRouterLLMClient(), secondary=fast_worker)
    orchestrator = ReActOrchestrator(
        hybrid_rag=hybrid_rag,
        worker=deep_worker,
        memory=memory,
        fast_worker=fast_worker,
    )
    logger.info("[Main] ConversationMemory + ReActOrchestrator đã sẵn sàng.")
    return memory, orchestrator


def process_user_input(
    user_input: Any,
    memory: Any,
    orchestrator: Any,
    consolidator: Any = None,
) -> Generator[str, None, None]:
    """Backward-compatible wrapper gọi RequestCoordinator.process()."""
    from src.core.coordinator import RequestCoordinator

    coordinator = RequestCoordinator(
        orchestrator=orchestrator,
        memory=memory,
        consolidator=consolidator,
    )
    yield from coordinator.process(user_input)


def _build_research_services(
    rag: Any, memory_store: Any, fast_worker: Any, deep_worker: Any
) -> tuple[Any, Any, Any]:
    """Khởi tạo DocumentIngestionService, CrossPaperService và CoAnalystService."""
    from src.core.claim_extractor import ScientificClaimExtractor
    from src.core.concept_hub import ConceptHub
    from src.services.co_analyst import CoAnalystService
    from src.services.cross_paper import CrossPaperService
    from src.services.document_ingestion_service import DocumentIngestionService
    from src.services.obsidian_note_writer import ObsidianNoteWriter

    embed_fn = getattr(getattr(rag, "qdrant", None), "embed_text", None)
    hub = ConceptHub(embed_func=embed_fn, store=memory_store)
    extractor = ScientificClaimExtractor(llm_client=fast_worker, concept_hub=hub)
    ingestion_svc = DocumentIngestionService(
        hybrid_rag=rag,
        memory_store=memory_store,
        llm_client=fast_worker,
        vault_path=VAULT_PATH,
        concept_hub=hub,
        claim_extractor=extractor,
        note_writer=ObsidianNoteWriter(VAULT_PATH),
    )
    cross_paper = CrossPaperService(vault_path=VAULT_PATH)
    co_analyst = CoAnalystService(hybrid_rag=rag, llm_client=deep_worker, memory_store=memory_store)
    return ingestion_svc, cross_paper, co_analyst


def _build_ai_stack(rag: Any, components: Dict[str, Any]) -> Optional[Callable]:
    """Lắp ráp DI cho Store, ProfileSync, Orchestrator, ResearchServices & Coordinator."""
    from src.core.conversation_memory import ConversationMemory
    from src.core.coordinator import RequestCoordinator
    from src.core.orchestrator import ReActOrchestrator
    from src.core.tool_registry import ToolRegistry
    from src.db.memory_store import SQLiteMemoryStore
    from src.infrastructure.llm.failover_client import FailoverLLMClient
    from src.infrastructure.llm.gemini_client import GeminiLLMClient
    from src.infrastructure.llm.openrouter_client import OpenRouterLLMClient
    from src.services.memory_consolidator import MemoryConsolidator
    from src.services.profile_sync import ProfileSyncService

    memory_store = SQLiteMemoryStore()
    components["memory_store"] = memory_store
    if hasattr(rag, "set_memory_store"):
        rag.set_memory_store(memory_store)

    profile_path = os.path.join(VAULT_PATH, "00_Cognitive_Profile", "User_Profile.md")
    profile_sync = ProfileSyncService(store=memory_store, profile_path=profile_path)
    try:
        profile_sync.sync()
    except Exception as exc:
        logger.warning("[Main] ProfileSync lần đầu bị lỗi (bỏ qua an toàn): %s", exc)
    components["profile_sync"] = profile_sync

    memory = ConversationMemory()
    fast_worker = GeminiLLMClient(model=FAST_LLM_MODEL)
    deep_worker = FailoverLLMClient(primary=OpenRouterLLMClient(), secondary=fast_worker)
    orchestrator = ReActOrchestrator(
        hybrid_rag=rag, worker=deep_worker, memory=memory, fast_worker=fast_worker, memory_store=memory_store
    )
    consolidator = MemoryConsolidator(
        memory=memory, memory_store=memory_store, gemini_api_key=GEMINI_API_KEY, profile_sync=profile_sync
    )
    consolidator.start_scheduler()
    ingestion_svc, cross_paper, co_analyst = _build_research_services(
        rag, memory_store, fast_worker, deep_worker
    )
    coordinator = RequestCoordinator(
        orchestrator=orchestrator,
        memory=memory,
        consolidator=consolidator,
        tool_registry=ToolRegistry(),
        co_analyst=co_analyst,
        profile_sync=profile_sync,
        memory_store=memory_store,
        cross_paper=cross_paper,
        hybrid_rag=rag,
    )
    components.update(
        {
            "memory": memory,
            "fast_worker": fast_worker,
            "orchestrator": orchestrator,
            "consolidator": consolidator,
            "ingestion_service": ingestion_svc,
            "coordinator": coordinator,
        }
    )
    return coordinator.process


def _cleanup_components(components: Dict[str, Any]) -> None:
    """Dọn dẹp tài nguyên tập trung từ SIGTERM hoặc khối finally."""
    if components.get("hotkey_thread"):
        try:
            components["hotkey_thread"].stop_listening()
            if not components["hotkey_thread"].wait(3000):
                components["hotkey_thread"].terminate()
        except Exception as exc:
            logger.debug("[Cleanup] hotkey_thread: %s", exc)

    for key, method in (
        ("window", "cleanup"),
        ("watcher", "stop"),
        ("orchestrator", "close"),
        ("rag", "close"),
        ("memory_store", "close"),
        ("consolidator", "stop_scheduler"),
    ):
        obj = components.get(key)
        if obj is not None and hasattr(obj, method):
            try:
                getattr(obj, method)()
            except Exception as exc:
                logger.debug("[Cleanup] %s: %s", key, exc)

    close_native_crash_log()
    gc.collect()
    logger.info("[Main] Đã dọn sạch tài nguyên.")


def create_shutdown_handler(components: Dict[str, Any]) -> Callable[[int, Any], None]:
    """Tạo hàm xử lý tín hiệu SIGTERM/SIGINT để dọn dẹp tài nguyên an toàn."""
    def shutdown(signum: int, frame: Any) -> None:
        logger.info("[Main] Nhận tín hiệu dừng (%s). Đang dọn dẹp...", signum)
        _cleanup_components(components)
        sys.exit(0)

    return shutdown


def _run_startup_maintenance(components: Dict[str, Any]) -> None:
    """Chạy catchup consolidation và reconcile pending Neo4j sync ở nền (không chặn UI)."""
    consolidator = components.get("consolidator")
    if consolidator is not None:
        try:
            consolidator.check_and_catchup()
        except Exception as exc:
            logger.warning("[StartupMaintenance] check_and_catchup lỗi: %s", exc)
    rag = components.get("rag")
    if rag is not None and hasattr(rag, "reconcile_pending_graph_sync"):
        try:
            rag.reconcile_pending_graph_sync()
        except Exception as exc:
            logger.warning("[StartupMaintenance] reconcile_pending_graph_sync lỗi: %s", exc)


def _schedule_background_maintenance(components: Dict[str, Any]) -> None:
    t = threading.Thread(
        target=_run_startup_maintenance,
        args=(components,),
        name="StartupMaintenance",
        daemon=True,
    )
    components["maintenance_thread"] = t
    t.start()


def _run_qt_cockpit(components: Dict[str, Any], process_fn: Optional[Callable]) -> int:
    """Khởi chạy PyQt6 Spotlight HUD, System Tray, Hotkeys và Event Loop."""
    from PyQt6.QtCore import QTimer
    from PyQt6.QtWidgets import QApplication
    from src.core.semantic_interceptor import SemanticInterceptor
    from src.infrastructure.tts import create_tts_provider
    from src.ui.spotlight import GlobalHotkeyWorker, SpotlightWindow
    from src.ui.tray import setup_system_tray

    app = QApplication(sys.argv)
    install_qt_message_handler()
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("Digital Scholar")

    rag = components.get("rag")
    embed_func = rag.qdrant.embed_text if rag is not None else (lambda _text: [0.0] * 768)
    interceptor = SemanticInterceptor(
        embed_func=embed_func,
        memory_store=components.get("memory_store"),
    )
    window = SpotlightWindow(
        process_fn=process_fn,
        intercept_fn=interceptor.intercept_fast,
        intercept_semantic_fn=interceptor.intercept_semantic,
        tts_provider=create_tts_provider(),
    )
    components["window"] = window
    components["tray"] = setup_system_tray(app, window)

    hotkey_thread = GlobalHotkeyWorker(parent=app)
    hotkey_thread.sig_toggle.connect(window.toggle_visibility)
    hotkey_thread.sig_voice.connect(window.toggle_voice_recording)
    hotkey_thread.sig_ptt_start.connect(window._on_ptt_start)
    hotkey_thread.sig_ptt_stop.connect(window._on_ptt_stop)
    hotkey_thread.start()
    components["hotkey_thread"] = hotkey_thread

    QTimer.singleShot(2000, lambda: _schedule_background_maintenance(components))

    sig_timer = QTimer()
    sig_timer.timeout.connect(lambda: None)
    sig_timer.start(500)
    logger.info("[Main] Digital Scholar V7.0-RC sẵn sàng (Ctrl+Space: HUD | Alt+V: Voice).")
    return app.exec()


def _safe_sync_profile(components: Dict[str, Any]) -> None:
    profile_sync = components.get("profile_sync")
    if profile_sync is None:
        return
    try:
        profile_sync.sync()
    except Exception as exc:
        logger.warning("[Main] Lỗi đồng bộ User_Profile.md: %s", exc)


def main() -> None:
    """Điểm khởi chạy chính của Digital Scholar."""
    enable_native_crash_log(Path(__file__).resolve().parent / "agent_crash.log")
    logger.info("[Main] Khởi động Digital Scholar V7.0-RC...")
    components: Dict[str, Any] = {}
    rag = init_database()
    components["rag"] = rag

    process_fn: Optional[Callable] = None
    if rag is not None:
        try:
            process_fn = _build_ai_stack(rag, components)
        except Exception as exc:
            logger.error("[Main] Lỗi khởi tạo Core AI Stack: %s", exc, exc_info=True)
        try:
            profile_path = os.path.join(VAULT_PATH, "00_Cognitive_Profile", "User_Profile.md")
            ingestion_svc = components.get("ingestion_service")
            components["watcher"] = init_watcher(
                rag,
                llm_client=components.get("fast_worker"),
                profile_path=profile_path,
                on_profile_changed=functools.partial(_safe_sync_profile, components),
                on_document_ingested=ingestion_svc.ingest_parsed_document if ingestion_svc else None,
            )
        except Exception as exc:
            logger.error("[Main] Lỗi khởi động InboxWatcher: %s", exc, exc_info=True)
    else:
        logger.warning("[Main] Bỏ qua Core AI & InboxWatcher vì Database không sẵn sàng.")

    shutdown_handler = create_shutdown_handler(components)
    signal.signal(signal.SIGTERM, shutdown_handler)
    signal.signal(signal.SIGINT, shutdown_handler)

    exit_code = 0
    try:
        exit_code = _run_qt_cockpit(components, process_fn)
    except ImportError as exc:
        logger.error("[Main] PyQt6 chưa cài đặt (%s). Chạy daemon nền...", exc)
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            logger.info("[Main] Dừng daemon theo Ctrl+C.")
    except Exception as exc:
        logger.error("[Main] Lỗi khởi tạo UI: %s", exc, exc_info=True)
        exit_code = 1
    finally:
        _cleanup_components(components)

    sys.exit(exit_code)


if __name__ == "__main__":
    main()
