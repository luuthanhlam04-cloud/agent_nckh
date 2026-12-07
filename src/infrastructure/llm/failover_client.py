import gc
import logging
import threading
from collections import OrderedDict
from typing import Any, Dict, Generator, List

from src.core.interfaces import ILLMClient
from src.shared.logging_setup import get_trace_id

logger = logging.getLogger("FailoverLLMClient")
_MAX_TELEMETRY_TRACES = 64


class FailoverLLMClient(ILLMClient):
    """
    LLM Client tự động chuyển vùng dự phòng (Auto-Failover).
    Ghi telemetry theo từng trace_id trong OrderedDict có Lock (tối đa 64 trace gần nhất)
    và lưu lịch sử mọi lần gọi trong cùng trace_id để không bị ghi đè khi chạy đồng thời.
    Thuộc tính `last_used_model` / `last_degraded` chỉ giữ để tương thích ngược, không dùng
    làm nguồn xác định model cho request cụ thể khi có nhiều request chạy song song.
    """

    def __init__(self, primary: ILLMClient, secondary: ILLMClient):
        self.primary = primary
        self.secondary = secondary
        self.last_used_model: str = ""
        self.last_degraded: bool = False
        self._telemetry_lock = threading.Lock()
        self._telemetry_by_trace: OrderedDict[str, List[Dict[str, Any]]] = OrderedDict()

    def _record_telemetry(self, trace_id: str, entry: Dict[str, Any]) -> None:
        key = trace_id or "-"
        with self._telemetry_lock:
            history = self._telemetry_by_trace.get(key)
            if history is None:
                history = []
                self._telemetry_by_trace[key] = history
            else:
                self._telemetry_by_trace.move_to_end(key)
            history.append(entry)
            while len(self._telemetry_by_trace) > _MAX_TELEMETRY_TRACES:
                self._telemetry_by_trace.popitem(last=False)

    def get_telemetry(self, trace_id: str) -> List[Dict[str, Any]]:
        """Trả về bản sao lịch sử các lần gọi LLM gắn với `trace_id`."""
        with self._telemetry_lock:
            return [dict(item) for item in self._telemetry_by_trace.get(trace_id, [])]

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        **kwargs
    ) -> Generator[str, None, None]:
        has_content = False
        primary_failed = False
        error_reason = ""
        tid = get_trace_id()
        primary_model = getattr(self.primary, "model", type(self.primary).__name__)
        self.last_used_model = primary_model
        self.last_degraded = False

        try:
            logger.info("[FailoverLLM] Đang thử sinh câu trả lời qua Primary (%s)...", primary_model)
            gen = self.primary.generate(system_prompt, user_prompt, **kwargs)
            for chunk in gen:
                if (
                    "sự cố kết nối API" in chunk
                    or "Key limit exceeded" in chunk
                    or "Error code: 403" in chunk
                    or "Error code: 402" in chunk
                    or "Error code: 404" in chunk
                    or "Error code: 429" in chunk
                ):
                    primary_failed = True
                    error_reason = chunk
                    break
                has_content = True
                yield chunk
        except Exception as e:
            primary_failed = True
            error_reason = str(e)

        if not primary_failed and has_content:
            self._record_telemetry(tid, {
                "primary_model": primary_model,
                "actual_model": primary_model,
                "degraded": False,
                "status": "primary_ok",
                "reason": "",
            })
            return

        sec_model = getattr(self.secondary, "model", type(self.secondary).__name__)
        reason_short = (error_reason or "empty_response")[:160]
        self.last_degraded = True
        self.last_used_model = sec_model
        logger.warning(
            "[DEGRADED_FALLBACK] primary=%s -> secondary=%s | reason=%s",
            primary_model,
            sec_model,
            reason_short,
        )
        try:
            yield "*(Đang chuyển tiếp sang LLM dự phòng)*\n\n"
            secondary_gen = self.secondary.generate(system_prompt, user_prompt, **kwargs)
            for chunk in secondary_gen:
                yield chunk
            self._record_telemetry(tid, {
                "primary_model": primary_model,
                "actual_model": sec_model,
                "degraded": True,
                "status": "degraded_fallback",
                "reason": reason_short,
            })
        except Exception as e:
            logger.error("[FailoverLLM] Secondary engine (%s) cũng thất bại: %s", sec_model, e, exc_info=True)
            self._record_telemetry(tid, {
                "primary_model": primary_model,
                "actual_model": "FAILED",
                "degraded": True,
                "status": "both_failed",
                "reason": str(e)[:160],
            })
            yield f"Cả hai động cơ suy luận đều gặp sự cố: {str(e)[:100]}"

    def close(self):
        try:
            self.primary.close()
        except Exception as e:
            logger.warning("[FailoverLLMClient] Lỗi đóng primary client: %s", e)
        try:
            self.secondary.close()
        except Exception as e:
            logger.warning("[FailoverLLMClient] Lỗi đóng secondary client: %s", e)
        gc.collect()
