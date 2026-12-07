"""
orchestrator.py — Bộ não điều phối suy luận ReAct & Fast-Track.
- Đã loại bỏ class chết WorkerEngine.
- Hỗ trợ song song Future có timeout trong Fast-Track + nối ConversationMemory vào _node_generate.
- Tách fast_worker (Flash) và deep worker (Pro) + tuân thủ Generator Law (A005).
"""
import concurrent.futures
import contextvars
import gc
import json
import logging
import re
import time
from typing import TYPE_CHECKING, Any, Dict, Generator, List, Literal, Optional, TypedDict

import google.genai as genai
from google.genai import types as genai_types
from pydantic import BaseModel, Field

from src.core.contracts.agent import EpistemicState, SourceHealth, WorkingState
from src.core.interfaces import ILLMClient, IMemoryStore
from src.core.orchestrator_config import OrchestratorConfig, get_config_for_intent
from src.core.prompt_builder import PromptBuilder, PromptContext
from src.shared.config import FAST_LLM_MODEL, GEMINI_API_KEY, WORKER_MODEL
from src.shared.logging_setup import trace_scope
from src.shared.metrics import PipelineMetrics, timed

if TYPE_CHECKING:
    from src.core.conversation_memory import ConversationMemory
    from src.core.interfaces import IKnowledgeStore

try:
    from ddgs import DDGS

    DDGS_AVAILABLE = True
except ImportError:
    DDGS_AVAILABLE = False

logger = logging.getLogger("Orchestrator")

CRITIQUE_MODEL = FAST_LLM_MODEL
MAX_SEARCH_ITER = 3
CRITIQUE_THRESHOLD = 8.0
WEB_SEARCH_MAX_RESULTS = 5
FAST_TRACK_WEB_CUES = (
    "giá", "thời tiết", "tin tức", "hôm nay", "mới nhất",
    "tra mạng", "google", "2026", "2025", "bao nhiêu",
)


class SelfCritiqueResult(BaseModel):
    relevance_score: float = Field(..., ge=0.0, le=10.0)
    answerability_score: float = Field(..., ge=0.0, le=10.0)
    missing_information: str = ""
    action_required: Literal["proceed", "force_web_search"]

    @property
    def avg_score(self) -> float:
        return (self.relevance_score + self.answerability_score) / 2


class AgentState(TypedDict, total=False):
    user_input: str
    context_chunks: List[Dict]
    web_results: List[str]
    critique: Optional[SelfCritiqueResult]
    final_answer: Any
    search_iterations: int
    error: Optional[str]
    metrics: Any
    _is_fast: bool
    query_vector: Optional[List[float]]


_CRITIQUE_SYSTEM_PROMPT = (
    "Bạn là bộ chấm điểm chất lượng ngữ cảnh (Self-Critique Agent).\n"
    "Trả về JSON theo schema: relevance_score (0-10), answerability_score (0-10), "
    "missing_information, action_required ('proceed' nếu avg >= 8.0 else 'force_web_search')."
)


class SelfCritiqueAgent:
    """Chấm điểm chất lượng ngữ cảnh RAG bằng Gemini Flash."""

    def __init__(self) -> None:
        self._model = None

    def _get_model(self) -> Any:
        if self._model is None:
            if not GEMINI_API_KEY or "điền" in GEMINI_API_KEY.lower():
                raise ValueError("[SelfCritiqueAgent] Cần GEMINI_API_KEY trong .env!")
            self._model = genai.Client(api_key=GEMINI_API_KEY)
        return self._model

    def evaluate(self, question: str, context_chunks: List[Dict]) -> SelfCritiqueResult:
        """Chấm điểm ngữ cảnh RAG so với câu hỏi."""
        if not context_chunks:
            return SelfCritiqueResult(
                relevance_score=0.0,
                answerability_score=0.0,
                missing_information="Không có ngữ cảnh nào từ kho nội bộ.",
                action_required="force_web_search",
            )

        context_text = "\n\n".join(
            f"[Chunk {i+1}] {c.get('text', '')[:500]}" for i, c in enumerate(context_chunks[:5])
        )
        prompt = f"CÂU HỎI:\n{question}\n\nNGỮ CẢNH RAG:\n{context_text}\n\nĐánh giá:"
        try:
            response = self._get_model().models.generate_content(
                model=CRITIQUE_MODEL,
                contents=prompt,
                config=genai_types.GenerateContentConfig(
                    system_instruction=_CRITIQUE_SYSTEM_PROMPT,
                    response_mime_type="application/json",
                    response_schema=SelfCritiqueResult,
                    temperature=0.0,
                    max_output_tokens=256,
                ),
            )
            raw = re.sub(r"```(?:json)?\s*|\s*```", "", response.text.strip())
            return SelfCritiqueResult.model_validate(json.loads(raw))
        except Exception as e:
            logger.error("[SelfCritiqueAgent] Lỗi chấm điểm: %s. Fallback proceed.", e, exc_info=True)
            return SelfCritiqueResult(
                relevance_score=7.0,
                answerability_score=7.0,
                missing_information="",
                action_required="proceed",
            )


class ReActOrchestrator:
    """Máy trạng thái điều phối toàn bộ luồng suy luận ReAct và Fast-Track."""

    def __init__(
        self,
        hybrid_rag: Optional["IKnowledgeStore"] = None,
        worker: Optional[ILLMClient] = None,
        critique_agent: Optional[SelfCritiqueAgent] = None,
        memory: Optional["ConversationMemory"] = None,
        fast_worker: Optional[ILLMClient] = None,
        memory_store: Optional[IMemoryStore] = None,
    ) -> None:
        if worker is None:
            raise ValueError("worker (ILLMClient) must be provided")
        self._rag = hybrid_rag
        self._worker = worker
        self._fast_worker = fast_worker or worker
        self._memory = memory
        self._memory_store = memory_store
        self._critique = critique_agent or SelfCritiqueAgent()
        self._last_sources: List[str] = []
        self._last_working_state: Optional[WorkingState] = None

    def _load_profile_text(self) -> str:
        if self._memory_store is None or not hasattr(self._memory_store, "get_traits"):
            return ""
        try:
            traits = self._memory_store.get_traits(status="active")
            return PromptBuilder.format_cognitive_profile(traits) if traits else ""
        except Exception as exc:
            logger.debug("[ReAct] Không đọc được cognitive profile: %s", exc)
            return ""

    def set_rag(self, hybrid_rag: Any) -> None:
        """Inject HybridRAG sau khi khởi tạo."""
        self._rag = hybrid_rag

    def _node_retrieve(self, state: AgentState) -> AgentState:
        if self._rag is None:
            return {**state, "context_chunks": []}
        try:
            with timed(state["metrics"], "qdrant_ms"):
                kwargs: Dict[str, Any] = {
                    "query": state["user_input"],
                    "top_k": 5,
                    "metrics": state["metrics"],
                }
                if state.get("query_vector") is not None:
                    kwargs["query_vector"] = state["query_vector"]
                context_chunks = self._rag.retrieve_context(**kwargs)
            state["metrics"].chunks_retrieved = len(context_chunks)
            self._last_sources = list({c.get("source", "") for c in context_chunks if c.get("source")})
            return {**state, "context_chunks": context_chunks}
        except Exception as e:
            logger.error("[ReAct:RETRIEVE] Lỗi truy xuất RAG: %s", e, exc_info=True)
            return {**state, "context_chunks": [], "error": str(e)}

    def _node_critique(self, state: AgentState) -> AgentState:
        try:
            with timed(state["metrics"], "critique_ms"):
                critique = self._critique.evaluate(
                    question=state["user_input"],
                    context_chunks=state.get("context_chunks", []),
                )
            state["metrics"].critique_rounds += 1
            state["metrics"].critique_score = critique.relevance_score
            return {**state, "critique": critique}
        except Exception as e:
            logger.error("[ReAct:CRITIQUE] Lỗi: %s", e, exc_info=True)
            return {
                **state,
                "critique": SelfCritiqueResult(
                    relevance_score=7.0,
                    answerability_score=7.0,
                    missing_information="",
                    action_required="proceed",
                ),
            }

    def _node_web_search(self, state: AgentState) -> AgentState:
        current_iter = state.get("search_iterations", 0)
        if current_iter >= MAX_SEARCH_ITER or not DDGS_AVAILABLE:
            return {**state, "search_iterations": current_iter + (0 if current_iter >= MAX_SEARCH_ITER else 1)}
        state["metrics"].web_search_used = True
        try:
            web_texts: List[str] = []
            with timed(state["metrics"], "web_search_ms"):
                with DDGS() as ddgs:
                    for r in ddgs.text(state["user_input"], max_results=WEB_SEARCH_MAX_RESULTS):
                        web_texts.append(f"[{r.get('title', '')}]\n{r.get('body', '')}")
            return {
                **state,
                "web_results": state.get("web_results", []) + web_texts,
                "search_iterations": current_iter + 1,
            }
        except Exception as e:
            logger.error("[ReAct:WEB_SEARCH] Lỗi DuckDuckGo: %s", e, exc_info=True)
            return {**state, "search_iterations": current_iter + 1}

    def _node_generate(self, state: AgentState) -> AgentState:
        from src.core.context_manager import ContextManager

        history_str = self._memory.get_context_string() if self._memory else ""
        profile_str = self._load_profile_text()
        with timed(state["metrics"], "prompt_build_ms"):
            ctx_mgr = ContextManager(max_tokens=8000)
            ctx = ctx_mgr.build_context(
                user_query=state["user_input"],
                rag_chunks=state.get("context_chunks", []),
                web_results=state.get("web_results", []),
                conversation_history=history_str,
                cognitive_profile=profile_str,
            )
            self._last_sources = ctx.doc_sources
            system_prompt, user_prompt = PromptBuilder.build_answer(ctx, fast=state.get("_is_fast", False))

        llm = self._fast_worker if state.get("_is_fast", False) else self._worker
        try:
            with timed(state["metrics"], "llm_generate_ms"):
                gen = llm.generate(system_prompt=system_prompt, user_prompt=user_prompt)
            return {**state, "final_answer": gen}
        except Exception as e:
            logger.error("[ReAct:GENERATE] Lỗi LLM: %s", e, exc_info=True)
            return {**state, "final_answer": f"Xin lỗi, hệ thống gặp sự cố: {str(e)[:100]}", "error": str(e)}

    def _should_search(self, state: AgentState) -> bool:
        critique = state.get("critique")
        if critique is None or state.get("search_iterations", 0) >= MAX_SEARCH_ITER:
            return False
        return critique.action_required == "force_web_search"

    @staticmethod
    def _needs_live_web(user_input: str, force_web: bool) -> bool:
        if force_web:
            return True
        lowered = user_input.lower()
        return any(cue in lowered for cue in FAST_TRACK_WEB_CUES)

    def _run_fast_track(
        self,
        user_input: str,
        config: OrchestratorConfig,
        force_web: bool = False,
        query_vector: Optional[List[float]] = None,
        web_fetcher: Any = None,
        timeout_sec: float = 8.0,
    ) -> Generator[str, None, None]:
        def _get_rag() -> str:
            try:
                if self._rag:
                    chunks = self._rag.retrieve_context(
                        query=user_input, top_k=config.retrieve.top_k, query_vector=query_vector
                    )
                    return PromptBuilder.format_rag_context(chunks)
            except Exception as e:
                logger.error("[FastTrack] Lỗi RAG: %s", e, exc_info=True)
            return ""

        def _get_web() -> str:
            if web_fetcher is not None:
                return web_fetcher(user_input)
            try:
                if DDGS_AVAILABLE:
                    results = DDGS().text(user_input, max_results=3)
                    return "\n".join(f"- {r['title']}: {r['body']}" for r in results)
            except Exception as e:
                logger.error("[FastTrack] Lỗi Web: %s", e, exc_info=True)
            return ""

        ws = WorkingState(trace_id="fast", request_origin="user_text", goal_domain="paper_vault")
        rag_text = web_text = ""
        use_web = self._needs_live_web(user_input, force_web) or web_fetcher is not None
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
            fut_rag = executor.submit(contextvars.copy_context().run, _get_rag)
            fut_web = executor.submit(contextvars.copy_context().run, _get_web) if use_web else None
            try:
                rag_text = fut_rag.result(timeout=timeout_sec)
                ws.record_fact("rag_context", EpistemicState.KNOWN_TRUE if rag_text else EpistemicState.UNKNOWN, SourceHealth.FRESH, "vault")
            except Exception as e:
                logger.warning("[FastTrack] RAG timeout/lỗi: %s", e)
                ws.record_fact("rag_context", EpistemicState.UNKNOWN, SourceHealth.UNAVAILABLE)
            if fut_web is not None:
                try:
                    web_text = fut_web.result(timeout=timeout_sec)
                    ws.record_fact("web_context", EpistemicState.KNOWN_TRUE if web_text else EpistemicState.UNKNOWN, SourceHealth.FRESH, "web")
                except Exception as e:
                    logger.warning("[FastTrack] Web timeout/lỗi: %s", e)
                    ws.record_fact("web_context", EpistemicState.UNKNOWN, SourceHealth.UNAVAILABLE)

        self._last_working_state = ws
        history_str = self._memory.get_context_string() if self._memory else ""
        ctx = PromptContext(
            user_query=user_input,
            rag_context=rag_text,
            web_context=web_text,
            conversation_history=history_str,
            cognitive_profile=self._load_profile_text(),
        )
        system_prompt, user_prompt = PromptBuilder.build_answer(ctx, fast=True)
        for chunk in self._fast_worker.generate(system_prompt=system_prompt, user_prompt=user_prompt):
            yield chunk

    def _run_deep_track(
        self,
        user_input: str,
        additional_context: Optional[List[Dict]],
        intent: str,
        query_vector: Optional[List[float]] = None,
        trace_id: Optional[str] = None,
    ) -> Generator[str, None, None]:
        metrics = PipelineMetrics(
            query=user_input,
            intent=intent,
            conversation_id=getattr(self._memory, "session_id", ""),
        )
        if trace_id:
            metrics.trace_id = trace_id
        state: AgentState = {
            "user_input": user_input,
            "context_chunks": additional_context or [],
            "web_results": [],
            "critique": None,
            "final_answer": "",
            "search_iterations": 0,
            "error": None,
            "metrics": metrics,
            "_is_fast": False,
            "query_vector": query_vector,
        }
        with trace_scope(metrics.trace_id):
            state = self._node_retrieve(state)
            state = self._node_critique(state)
            while self._should_search(state):
                prev_web_count = len(state.get("web_results", []))
                state = self._node_web_search(state)
                new_web = state.get("web_results", [])[prev_web_count:]
                state["context_chunks"] = state["context_chunks"] + [
                    {"text": w, "source": "web_search", "page": 0, "score": 0.7} for w in new_web
                ]
                state = self._node_critique(state)

            state = self._node_generate(state)
            t0 = time.perf_counter()
            answer = state["final_answer"]
            if isinstance(answer, str):
                metrics.llm_total_ms = (time.perf_counter() - t0) * 1000
                yield answer
            else:
                first = True
                for chunk in answer:
                    if first:
                        metrics.llm_first_token_ms = (time.perf_counter() - t0) * 1000
                        first = False
                    yield chunk
                metrics.llm_total_ms = (time.perf_counter() - t0) * 1000
            if hasattr(self._worker, "get_telemetry"):
                calls = self._worker.get_telemetry(metrics.trace_id)
                if calls:
                    metrics.llm_calls = calls
                    metrics.actual_model = str(calls[-1].get("actual_model", ""))
                    metrics.degraded_fallback = any(bool(c.get("degraded", False)) for c in calls)
            metrics.log_summary()

    def run(
        self,
        user_input: str,
        additional_context: Optional[List[Dict]] = None,
        intent: str = "research_query",
        force_web: bool = False,
        query_vector: Optional[List[float]] = None,
        trace_id: Optional[str] = None,
    ) -> Generator[str, None, None]:
        """Chạy toàn bộ luồng Fast-Track hoặc Deep-Track cho một câu hỏi."""
        config = get_config_for_intent(intent)
        if intent == "daily_task":
            yield from self._run_fast_track(
                user_input, config=config, force_web=force_web, query_vector=query_vector
            )
            return
        yield from self._run_deep_track(
            user_input,
            additional_context=additional_context,
            intent=intent,
            query_vector=query_vector,
            trace_id=trace_id,
        )

    def get_last_sources(self) -> list:
        """Trả về danh sách nguồn từ lần RAG gần nhất cho DocxExporter."""
        return list(self._last_sources)

    def close(self) -> None:
        """Dọn dẹp tài nguyên."""
        self._worker.close()
        if self._fast_worker is not self._worker and hasattr(self._fast_worker, "close"):
            self._fast_worker.close()
        gc.collect()
        logger.info("[ReActOrchestrator] Đã dọn sạch tài nguyên.")
