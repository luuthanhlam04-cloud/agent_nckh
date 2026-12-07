import logging
import gc
from typing import Any, Optional, Generator

from openai import OpenAI
from src.core.interfaces import ILLMClient
from src.shared.config import OPENROUTER_API_KEY, WORKER_MODEL

logger = logging.getLogger("OpenRouterLLMClient")
OPENROUTER_BASE = "https://openrouter.ai/api/v1"


def _format_usage_meta(usage_obj: Any) -> tuple[str, str]:
    """Định dạng usage và reasoning_tokens thực tế (không suy diễn nếu thiếu)."""
    if usage_obj is None:
        return "missing", "missing"
    pt = getattr(usage_obj, "prompt_tokens", None)
    ct = getattr(usage_obj, "completion_tokens", None)
    tt = getattr(usage_obj, "total_tokens", None)
    details = getattr(usage_obj, "completion_tokens_details", None)
    rt = getattr(details, "reasoning_tokens", None) if details is not None else None
    usage_str = f"prompt={pt if pt is not None else 'missing'},completion={ct if ct is not None else 'missing'},total={tt if tt is not None else 'missing'}"
    return usage_str, (str(rt) if rt is not None else "missing")


class OpenRouterLLMClient(ILLMClient):
    """
    Gọi các LLM mạnh (Gemini Pro, Claude Sonnet...) qua cổng OpenRouter.
    Hỗ trợ streaming output (Generator) kèm log metadata thực tế khi content rỗng.
    """

    def __init__(self, model: str = WORKER_MODEL):
        self.model = model
        self._client: Optional[OpenAI] = None

    def _get_client(self) -> OpenAI:
        """Lazy-init OpenAI client trỏ về OpenRouter endpoint."""
        if self._client is None:
            if not OPENROUTER_API_KEY or "điền" in OPENROUTER_API_KEY.lower():
                raise ValueError(
                    "[OpenRouterLLMClient] OPENROUTER_API_KEY chưa được điền vào .env!"
                )
            self._client = OpenAI(
                base_url=OPENROUTER_BASE,
                api_key=OPENROUTER_API_KEY,
            )
            logger.info(f"[OpenRouterLLMClient] OpenRouter client sẵn sàng. Model: {self.model}")
        return self._client

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.7,
        max_tokens: int = 2048,
        **kwargs
    ) -> Generator[str, None, None]:
        """Sinh câu trả lời từ LLM thông qua OpenRouter (Streaming)."""
        client = self._get_client()
        logger.info(f"[OpenRouterLLMClient] Gọi {self.model} qua OpenRouter...")

        try:
            response = client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=temperature,
                max_tokens=max_tokens,
                stream=True,
                stream_options={"include_usage": True},
            )
            emitted = False
            finish_reason: Optional[str] = None
            has_reasoning = False
            usage_obj: Any = None
            for chunk in response:
                if getattr(chunk, "usage", None) is not None:
                    usage_obj = chunk.usage
                if chunk.choices:
                    choice = chunk.choices[0]
                    if getattr(choice, "finish_reason", None):
                        finish_reason = choice.finish_reason
                    delta = getattr(choice, "delta", None)
                    if delta is not None:
                        if getattr(delta, "reasoning", None) or getattr(delta, "reasoning_content", None):
                            has_reasoning = True
                        content = getattr(delta, "content", None)
                        if content:
                            emitted = True
                            yield content
            if not emitted:
                usage_str, reasoning_toks = _format_usage_meta(usage_obj)
                logger.warning(
                    "[OpenRouterLLMClient] Model '%s' trả về 0 ký tự content | "
                    "finish_reason=%s | has_reasoning=%s | usage=%s | reasoning_tokens=%s",
                    self.model,
                    finish_reason or "missing",
                    has_reasoning,
                    usage_str,
                    reasoning_toks,
                )

        except Exception as e:
            error_msg = str(e)
            if "safety" in error_msg.lower() or "SAFETY" in error_msg:
                logger.warning("[OpenRouterLLMClient] Kích hoạt bộ lọc an toàn (model=%s).", self.model)
                yield (
                    "Tài liệu nghiên cứu chuyên ngành chứa thuật ngữ nhạy cảm "
                    "bị bộ lọc an toàn từ chối xử lý. Vui lòng thử diễn đạt lại câu hỏi."
                )
                return
            logger.error("[OpenRouterLLMClient] Lỗi gọi API (model=%s): %s", self.model, e, exc_info=True)
            yield f"Hệ thống lõi gặp sự cố kết nối API: {str(e)[:100]}. Vui lòng thử lại sau."

    def close(self):
        """Giải phóng client sau khi dùng."""
        if self._client:
            self._client = None
            gc.collect()
