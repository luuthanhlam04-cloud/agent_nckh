import time
import uuid
import logging
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Iterator

_log = logging.getLogger("Metrics")


@dataclass
class PipelineMetrics:
    # Correlation IDs
    session_id: str = field(default_factory=lambda: str(uuid.uuid4())[:8])
    conversation_id: str = ""
    request_id: str = field(default_factory=lambda: str(uuid.uuid4())[:8])
    trace_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])

    # Query info
    query: str = ""
    intent: str = ""

    # Performance (ms)
    embedding_ms: float = 0.0
    qdrant_ms: float = 0.0
    neo4j_ms: float = 0.0
    critique_ms: float = 0.0
    llm_first_token_ms: float = 0.0
    llm_total_ms: float = 0.0
    tts_ms: float = 0.0
    stt_ms: float = 0.0
    vad_to_stt_ms: float = 0.0
    planner_ms: float = 0.0
    rag_local_ms: float = 0.0
    rag_global_ms: float = 0.0
    llm_ttft_ms: float = 0.0
    tts_ttfc_ms: float = 0.0

    # Quality & LLM Telemetry
    chunks_retrieved: int = 0
    critique_rounds: int = 0
    critique_score: float = 0.0
    web_search_used: bool = False
    actual_model: str = ""
    degraded_fallback: bool = False
    llm_calls: list = field(default_factory=list)

    # Trace Tree Events
    trace_events: list = field(default_factory=list)

    def add_trace_event(self, stage: str, ms: float, **kwargs: Any) -> None:
        """Ghi lại 1 bước thực thi trong Trace Tree của PipelineMetrics."""
        event: dict[str, Any] = {"stage": stage, "ms": ms, "trace_id": self.trace_id}
        event.update(kwargs)
        self.trace_events.append(event)

    def print_trace_tree(self) -> None:
        """In Trace Tree ra logger khi bật chế độ theo dõi hiệu năng."""
        _log.info("=== [TRACE %s] PIPELINE TREE ===", self.trace_id)
        for event in self.trace_events:
            stage = str(event.get("stage", "unknown")).upper()
            ms = float(event.get("ms", 0.0))
            details = ", ".join(
                f"{k}={v}" for k, v in event.items() if k not in ("stage", "ms", "trace_id")
            )
            blocks = min(int(ms / 10), 20)
            bar = "■" * blocks
            _log.info(f"{stage:<15} | {ms:>6.1f}ms | {bar:<20} | {details}")
        _log.info("=============================")

    def log_summary(self) -> None:
        """Ghi log tóm tắt các chỉ số độ trễ chính của 1 lượt yêu cầu."""
        _log.info(
            "[Metrics] trace=%s req=%s conv=%s intent=%s "
            "model=%s degraded=%s calls=%d "
            "embed=%.0fms qdrant=%.0fms planner=%.0fms critique=%.0fms "
            "llm_ttft=%.0fms llm_total=%.0fms tts_ttfc=%.0fms "
            "chunks=%d rounds=%d web=%s",
            self.trace_id,
            self.request_id,
            self.conversation_id[:8],
            self.intent,
            self.actual_model or "-",
            self.degraded_fallback,
            len(self.llm_calls),
            self.embedding_ms,
            self.qdrant_ms,
            self.planner_ms,
            self.critique_ms,
            self.llm_ttft_ms or self.llm_first_token_ms,
            self.llm_total_ms,
            self.tts_ttfc_ms or self.tts_ms,
            self.chunks_retrieved,
            self.critique_rounds,
            self.web_search_used,
        )


def summarize_percentiles(samples: list[float]) -> dict[str, float]:
    """Tính P50, P95 và giá trị trung bình (ms) cho danh sách mẫu độ trễ."""
    if not samples:
        return {"count": 0.0, "mean": 0.0, "p50": 0.0, "p95": 0.0}
    ordered = sorted(float(x) for x in samples)
    n = len(ordered)

    def _pct(p: float) -> float:
        idx = (n - 1) * p
        lo = int(idx)
        hi = min(lo + 1, n - 1)
        frac = idx - lo
        return round(ordered[lo] + (ordered[hi] - ordered[lo]) * frac, 3)

    return {
        "count": float(n),
        "mean": round(sum(ordered) / n, 3),
        "p50": _pct(0.50),
        "p95": _pct(0.95),
    }


@contextmanager
def timed(metrics: PipelineMetrics, field_name: str, add_trace: bool = True, **trace_kwargs: Any) -> Iterator[None]:
    """Context manager đo thời gian chạy (ms) và lưu vào PipelineMetrics."""
    t0 = time.perf_counter()
    yield
    elapsed = round((time.perf_counter() - t0) * 1000, 2)
    setattr(metrics, field_name, elapsed)
    if add_trace:
        metrics.add_trace_event(stage=field_name.replace("_ms", ""), ms=elapsed, **trace_kwargs)
