"""
src/core/coordinator.py — RequestCoordinator (Application Orchestration Gateway).
Kết nối UI với ToolRegistry, CoAnalystService, ProfileSyncService và ReActOrchestrator.
"""
import hashlib
import logging
import re
import uuid
from typing import Any, Dict, Generator, Optional

from src.core.contracts.agent import InfoDomain, RequestOrigin, WorkingState
from src.core.contracts.memory import CognitiveTrait
from src.core.tool_registry import ToolRegistry
from src.shared.logging_setup import trace_scope

logger = logging.getLogger("Coordinator")


def _map_intent_to_domain(intent_type: str) -> InfoDomain:
    mapping: Dict[str, InfoDomain] = {
        "EXPORT_DOCX": "report_export",
        "co_analyze": "co_analysis",
        "compare_papers": "cross_paper",
        "memory_crud": "user_preference",
        "daily_task": "live_web",
        "research_query": "paper_vault",
    }
    return mapping.get(intent_type, "paper_vault")


class RequestCoordinator:
    """Điều phối request từ UI qua ToolRegistry tới đúng Service / Orchestrator."""

    def __init__(
        self,
        orchestrator: Any,
        memory: Any,
        consolidator: Any = None,
        tool_registry: Optional[ToolRegistry] = None,
        co_analyst: Any = None,
        profile_sync: Any = None,
        memory_store: Any = None,
        cross_paper: Any = None,
        hybrid_rag: Any = None,
    ) -> None:
        self._orchestrator = orchestrator
        self._memory = memory
        self._consolidator = consolidator
        self._registry = tool_registry or ToolRegistry()
        self._co_analyst = co_analyst
        self._profile_sync = profile_sync
        self._memory_store = memory_store
        self._cross_paper = cross_paper
        self._rag = hybrid_rag

    def process(self, user_input: Any) -> Generator[str, None, None]:
        """Điểm vào duy nhất từ AIWorker, trả về chuỗi stream cho UI."""
        trace_id = uuid.uuid4().hex[:12]
        with trace_scope(trace_id):
            try:
                intent_type, query, topic, extra = self._parse_input(user_input)
                origin: RequestOrigin = extra.get("request_origin", "user_text")
                domain = _map_intent_to_domain(intent_type)
                ws = WorkingState(trace_id=trace_id, request_origin=origin, goal_domain=domain)
                plan = self._registry.plan(
                    ws, prefer_write=(intent_type in ("EXPORT_DOCX", "memory_crud"))
                )
                logger.info("[Coordinator] Plan=%s", plan.format_summary())
                if plan.blocked_reason:
                    yield plan.blocked_reason
                    return

                if intent_type == "EXPORT_DOCX":
                    yield from self._handle_export(topic or query)
                elif intent_type == "memory_crud":
                    yield from self._handle_memory_crud(query)
                elif intent_type == "co_analyze":
                    yield from self._handle_co_analyze(query)
                elif intent_type == "compare_papers":
                    yield from self._handle_compare_papers(query, extra, trace_id=trace_id)
                else:
                    yield from self._handle_query(query, intent_type, extra, trace_id=trace_id)
            except Exception as e:
                logger.error("[Coordinator] Lỗi xử lý: %s", e, exc_info=True)
                yield f"Lỗi hệ thống: {str(e)}"

    def _parse_input(self, user_input: Any) -> tuple[str, str, str, dict]:
        if isinstance(user_input, dict):
            return (
                user_input.get("intent", "research_query"),
                user_input.get("query", ""),
                user_input.get("topic", ""),
                user_input,
            )
        return "research_query", str(user_input), "", {}

    def _handle_export(self, topic: str) -> Generator[str, None, None]:
        try:
            from src.services.docx_exporter import DocxExporter

            _path, answer = DocxExporter(orchestrator=self._orchestrator).export(topic=topic)
            yield answer
        except Exception as e:
            logger.error("[Coordinator] Lỗi DocxExporter: %s", e, exc_info=True)
            yield f"Lỗi xuất báo cáo: {str(e)[:100]}"

    def _handle_memory_crud(self, query: str) -> Generator[str, None, None]:
        if self._memory_store is None:
            yield "Kho hồ sơ tư duy chưa sẵn sàng."
            return
        low = query.lower()
        m_id = re.search(r"(mem_[A-Za-z0-9_]+)", query)
        if ("xóa" in low or "quên" in low) and m_id:
            ok = self._memory_store.mark_tombstone(m_id.group(1))
            if self._profile_sync:
                self._profile_sync.sync()
            yield f"Đã xóa mềm ghi nhớ {m_id.group(1)}." if ok else f"Không tìm thấy {m_id.group(1)}."
            return

        cleaned = re.sub(
            r"^(?:lưu vào hồ sơ|cập nhật hồ sơ|nhớ giúp tôi)\s*(?:rằng|:)?\s*",
            "",
            query,
            flags=re.IGNORECASE,
        ).strip()
        if not cleaned:
            yield "Bạn muốn lưu nội dung gì vào hồ sơ tư duy?"
            return
        mid = m_id.group(1) if m_id else f"mem_{hashlib.sha1(cleaned.encode('utf-8')).hexdigest()[:8]}"
        self._memory_store.upsert_trait(
            CognitiveTrait(memory_id=mid, block="thinking_style", statement=cleaned, source="manual", version=1)
        )
        if self._profile_sync:
            self._profile_sync.sync()
        yield f"Đã lưu vào Hồ sơ Tư duy (`{mid}`): {cleaned}"

    def _handle_co_analyze(self, query: str) -> Generator[str, None, None]:
        if self._co_analyst is None:
            yield from self._handle_query(query, "research_query", {})
            return
        out = self._co_analyst.analyze(query=query)
        lines = ["### Đồng Phân Tích Toàn Cảnh"]
        if out.gems:
            lines.append("\n**Phương pháp luận đáng học (Methodological Gems):**")
            lines.extend(f"- {g.summary} `[{g.evidence_id}]`" for g in out.gems)
        if out.caveats:
            lines.append("\n**Chi tiết / Giả định ẩn (Hidden Caveats):**")
            lines.extend(f"- **[{c.caveat_type}]** {c.summary} `[{c.evidence_id}]`" for c in out.caveats)
        if out.follow_up_question:
            lines.append(f"\n**Câu hỏi thảo luận tiếp:** {out.follow_up_question}")
        yield "\n".join(lines)

    def _handle_compare_papers(
        self, query: str, extra: dict, trace_id: Optional[str] = None
    ) -> Generator[str, None, None]:
        claims = list(extra.get("claims") or [])
        if not claims and self._rag is not None and hasattr(self._rag, "neo4j"):
            try:
                claims = self._rag.neo4j.query_scientific_claims(topic=query, limit=40)
            except Exception as exc:
                logger.warning("[Coordinator] Không truy vấn được ScientificClaim từ Neo4j: %s", exc)

        if self._cross_paper is None or len(claims) < 2:
            if not claims:
                yield "Chưa đủ ScientificClaim có bằng chứng trên Neo4j để đối chiếu trực tiếp; chuyển sang phân tích tổng hợp:\n\n"
            yield from self._handle_query(query, "research_query", extra, trace_id=trace_id)
            return

        comparisons, canvas_path = self._cross_paper.compare_claims(
            claims, topic=query[:60] or "Cross-Paper Analysis", export_canvas=True
        )
        if not comparisons:
            yield "Không tìm thấy cặp luận điểm dùng chung CanonicalConcept giữa các bài báo phù hợp."
            return
        claims_by_id = {c.claim_id: c for c in claims}
        lines = ["### Đối Chiếu Đa Bài Báo (Cross-Paper Reasoning)"]
        for cmp_i in comparisons:
            ev_a = claims_by_id.get(cmp_i.claim_a_id).evidence_id if cmp_i.claim_a_id in claims_by_id else cmp_i.claim_a_id
            ev_b = claims_by_id.get(cmp_i.claim_b_id).evidence_id if cmp_i.claim_b_id in claims_by_id else cmp_i.claim_b_id
            lines.append(
                f"- **{cmp_i.paper_a} vs {cmp_i.paper_b} [`{cmp_i.relation}`]:** "
                f"{cmp_i.reason} (`{ev_a}`, `{ev_b}`)"
            )
        if canvas_path:
            lines.append(f"\n**Obsidian Canvas:** `{canvas_path}`")
        yield "\n".join(lines)

    def _handle_query(
        self, query: str, intent_type: str, extra: dict, trace_id: Optional[str] = None
    ) -> Generator[str, None, None]:
        run_kwargs: Dict[str, Any] = {
            "user_input": query,
            "intent": intent_type,
            "force_web": bool(extra.get("force_web", False)),
            "query_vector": extra.get("query_vector"),
        }
        if trace_id is not None:
            run_kwargs["trace_id"] = trace_id
        gen = self._orchestrator.run(**run_kwargs)
        full_answer = ""
        if isinstance(gen, str):
            full_answer = gen
            yield gen
        else:
            for chunk in gen:
                if chunk:
                    full_answer += chunk
                    yield chunk

        if full_answer and self._memory is not None:
            try:
                self._memory.add(user_input=query, agent_response=full_answer)
            except Exception as e:
                logger.warning("[Coordinator] Không ghi được memory: %s", e)

        is_research = intent_type == "research_query" or any(
            k in query.lower() for k in ("nghiên cứu", "paper", "giả định", "gap", "rag", "mô hình", "thuật toán")
        )
        if is_research and full_answer and len(full_answer) > 80:
            try:
                from src.services.research_journal import ResearchJournalService

                yield ResearchJournalService.generate_socratic_prompt(topic=query)
            except Exception as e:
                logger.debug("[Coordinator] Socratic hint skipped: %s", e)
