"""
src/shared/logging_setup.py — Hạ tầng Logging & Crash Observability (Layer 0).
Cung cấp:
  - RotatingFileHandler cho `agent.log` (5MB x 3) và `agent_errors.log` (2MB x 3, >= WARNING)
  - Format có timestamp.ms, threadName, trace_id (contextvars) và vị trí `file:line:func`
  - RedactingFormatter che API key, Bearer token, query secrets và mật khẩu URI
  - Hook toàn cục cho Main Thread, Thread nền, Qt qInstallMessageHandler và
    faulthandler (ghi Python stack dump của các thread khi xảy ra fatal OS signal
    được hỗ trợ; không bảo đảm cung cấp đầy đủ native C++ stack trace)
"""
import contextvars
import faulthandler
import logging
import os
import platform
import re
import sys
import threading
from contextlib import contextmanager
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, IO, Iterator, Optional

PROJECT_ROOT = Path(__file__).resolve().parents[2]
logger = logging.getLogger("LoggingSetup")
_TRACE_ID_VAR: contextvars.ContextVar[str] = contextvars.ContextVar("ds_trace_id", default="-")
_MANAGED_ATTR = "_ds_managed_handler"
_CRASH_LOG_HANDLE: Optional[IO[str]] = None
_PREV_QT_HANDLER: Any = None
_ORIG_SYS_HOOK = sys.excepthook
_ORIG_THREAD_HOOK = threading.excepthook

_FILE_LOG_FORMAT = (
    "[%(asctime)s.%(msecs)03d] [%(levelname)-7s] [%(threadName)s] "
    "[trace=%(trace_id)s] [%(filename)s:%(lineno)d:%(funcName)s] %(message)s"
)
_CONSOLE_LOG_FORMAT = (
    "[%(asctime)s] [%(levelname)-7s] [trace=%(trace_id)s] "
    "[%(filename)s:%(lineno)d] %(message)s"
)

_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"sk-or-v1-[A-Za-z0-9_-]{12,}"), "[REDACTED_KEY]"),
    (re.compile(r"AIza[A-Za-z0-9_-]{20,}"), "[REDACTED_KEY]"),
    (re.compile(r"\bAQ\.[A-Za-z0-9_-]{20,}"), "[REDACTED_KEY]"),
    (re.compile(r"(Bearer\s+)[A-Za-z0-9._~+/=%-]{16,}", re.IGNORECASE), r"\1[REDACTED]"),
    (
        re.compile(
            r"([?&](?:api_?key|key|token|TrustedClientToken|Sec-MS-GEC|password|access_token)(?:=|%3D))[^&\s'\"]+",
            re.IGNORECASE,
        ),
        r"\1[REDACTED]",
    ),
    (re.compile(r"([a-z][a-z0-9+.-]*://[^:\s/@]+:)[^@\s/]+(@)", re.IGNORECASE), r"\1[REDACTED]\2"),
    (
        re.compile(
            r"((?:[\"']?(?:authorization|x-api-key|api[_-]?key|access[_-]?token|refresh[_-]?token|password|client_secret)[\"']?\s*[:=]\s*[\"']?)(?:Bearer\s+)?)[A-Za-z0-9._~+/=%-]{12,}",
            re.IGNORECASE,
        ),
        r"\1[REDACTED]",
    ),
)


def get_trace_id() -> str:
    """Lấy trace_id hiện tại của luồng/ngữ cảnh đang chạy."""
    return _TRACE_ID_VAR.get()


def set_trace_id(trace_id: str) -> contextvars.Token[str]:
    """Gán trace_id vào ContextVar hiện tại và trả về token để khôi phục."""
    return _TRACE_ID_VAR.set(trace_id or "-")


@contextmanager
def trace_scope(trace_id: str) -> Iterator[str]:
    """Gắn trace_id cho toàn bộ log trong phạm vi một request."""
    val = trace_id or "-"
    token = _TRACE_ID_VAR.set(val)
    try:
        yield val
    finally:
        _TRACE_ID_VAR.reset(token)


def redact_secrets(text: str) -> str:
    """Ẩn API key, token và mật khẩu URI trước khi ghi ra console hoặc file log."""
    if not text:
        return text
    masked = text
    for pattern, repl in _SECRET_PATTERNS:
        masked = pattern.sub(repl, masked)
    return masked


class TraceContextFilter(logging.Filter):
    """Bơm trường `trace_id` vào mọi LogRecord kể cả từ thư viện ngoài."""

    def filter(self, record: logging.LogRecord) -> bool:
        if not hasattr(record, "trace_id"):
            record.trace_id = get_trace_id()
        return True


class RedactingFormatter(logging.Formatter):
    """Formatter chuẩn kèm tự động che bí mật trên cả message và traceback."""

    def format(self, record: logging.LogRecord) -> str:
        if not hasattr(record, "trace_id"):
            record.trace_id = get_trace_id()
        return redact_secrets(super().format(record))


def _clear_managed_handlers(root: logging.Logger) -> None:
    """Đóng và gỡ các handler cũ do module quản lý để tránh nhân đôi dòng log."""
    for handler in list(root.handlers):
        if getattr(handler, _MANAGED_ATTR, False):
            root.removeHandler(handler)
            try:
                handler.close()
            except (OSError, ValueError) as exc:
                logger.debug("[LoggingSetup] close handler: %s", exc)


def _configure_third_party_levels() -> None:
    for noisy in ("httpx", "apscheduler", "urllib3"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    for err_only in ("neo4j.notifications", "transformers", "huggingface_hub"):
        logging.getLogger(err_only).setLevel(logging.ERROR)


def _attach_handler(root: logging.Logger, handler: logging.Handler, level: int, fmt: str, datefmt: str) -> None:
    handler.setLevel(level)
    handler.setFormatter(RedactingFormatter(fmt=fmt, datefmt=datefmt))
    handler.addFilter(TraceContextFilter())
    setattr(handler, _MANAGED_ATTR, True)
    root.addHandler(handler)


def enable_native_crash_log(crash_path: Optional[Path] = None) -> None:
    """Bật faulthandler ghi Python stack dump của các thread khi gặp fatal OS signal ra agent_crash.log."""
    global _CRASH_LOG_HANDLE
    close_native_crash_log()
    target = Path(crash_path) if crash_path else (PROJECT_ROOT / "agent_crash.log")
    target.parent.mkdir(parents=True, exist_ok=True)
    _CRASH_LOG_HANDLE = open(target, "a", encoding="utf-8")
    faulthandler.enable(file=_CRASH_LOG_HANDLE, all_threads=True)


def close_native_crash_log() -> None:
    """Đóng file handle faulthandler an toàn khi tắt app hoặc trong test."""
    global _CRASH_LOG_HANDLE
    if _CRASH_LOG_HANDLE is not None:
        try:
            faulthandler.disable()
        except (OSError, RuntimeError, ValueError) as exc:
            logger.debug("[LoggingSetup] faulthandler.disable: %s", exc)
        try:
            _CRASH_LOG_HANDLE.close()
        except (OSError, ValueError) as exc:
            logger.debug("[LoggingSetup] close crash log: %s", exc)
        _CRASH_LOG_HANDLE = None


def setup_logging(
    log_dir: Optional[Path] = None,
    level: int = logging.INFO,
    enable_crash_log: bool = False,
) -> Path:
    """Cấu hình hệ thống log xoay vòng (agent.log + agent_errors.log) và lọc bí mật."""
    base_dir = Path(log_dir) if log_dir else PROJECT_ROOT
    base_dir.mkdir(parents=True, exist_ok=True)

    root = logging.getLogger()
    root.setLevel(level)
    _clear_managed_handlers(root)

    agent_log_path = base_dir / "agent.log"
    error_log_path = base_dir / "agent_errors.log"

    _attach_handler(root, logging.StreamHandler(sys.stdout), level, _CONSOLE_LOG_FORMAT, "%H:%M:%S")
    _attach_handler(
        root,
        RotatingFileHandler(agent_log_path, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"),
        level,
        _FILE_LOG_FORMAT,
        "%Y-%m-%d %H:%M:%S",
    )
    _attach_handler(
        root,
        RotatingFileHandler(error_log_path, maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8"),
        logging.WARNING,
        _FILE_LOG_FORMAT,
        "%Y-%m-%d %H:%M:%S",
    )
    _configure_third_party_levels()

    if enable_crash_log:
        enable_native_crash_log(base_dir / "agent_crash.log")

    logger.info(
        "=== DIGITAL SCHOLAR SESSION START (pid=%d, py=%s, log_dir=%s) ===",
        os.getpid(),
        platform.python_version(),
        base_dir,
    )
    return agent_log_path


def install_exception_hooks() -> None:
    """Bắt mọi exception chưa xử lý ở Main Thread và toàn bộ Background Thread."""

    def _sys_hook(exc_type: Any, exc_value: Any, exc_tb: Any) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            _ORIG_SYS_HOOK(exc_type, exc_value, exc_tb)
            return
        logging.getLogger("UncaughtMain").critical(
            "Uncaught exception in main thread: %s",
            exc_value,
            exc_info=(exc_type, exc_value, exc_tb),
        )
        _ORIG_SYS_HOOK(exc_type, exc_value, exc_tb)

    def _thread_hook(args: threading.ExceptHookArgs) -> None:
        if args.exc_type is SystemExit:
            return
        tname = getattr(args.thread, "name", "unknown")
        logging.getLogger("UncaughtThread").critical(
            "Uncaught exception in thread '%s': %s",
            tname,
            args.exc_value,
            exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
        )
        _ORIG_THREAD_HOOK(args)

    sys.excepthook = _sys_hook
    threading.excepthook = _thread_hook


def install_qt_message_handler() -> bool:
    """Chuyển hướng cảnh báo/lỗi nội bộ của PyQt6 (qWarning/qCritical/qFatal) vào agent.log."""
    global _PREV_QT_HANDLER
    try:
        from PyQt6.QtCore import QtMsgType, qInstallMessageHandler
    except ImportError:
        return False

    qt_logger = logging.getLogger("QtRuntime")

    def _qt_handler(msg_type: Any, context: Any, message: str) -> None:
        loc = f"{context.file}:{context.line}" if context and getattr(context, "file", None) else "qt"
        text = f"[{loc}] {message}"
        if msg_type == QtMsgType.QtWarningMsg:
            qt_logger.warning(text)
        elif msg_type in (QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
            qt_logger.error(text)
        else:
            qt_logger.debug(text)

    _PREV_QT_HANDLER = qInstallMessageHandler(_qt_handler)
    return True
