"""
src/services/co_analyst.py — Người Đồng Phân Tích Toàn Cảnh (Panoramic Co-Analyst).
Kết hợp Local Retrieval (60% ngân sách) + Global Structural Section Sweep (40% ngân sách),
phát hiện Methodological Gem & 4 loại Hidden Caveat, kiểm chứng 100% evidence_id đầu ra.
"""
import json
import logging
import re
from typing import Any, Dict, List, Literal, Optional, Sequence

from pydantic import BaseModel, Field

from src.core.contracts.evidence import EvidenceSpan, make_evidence_id
from src.core.interfaces import ILLMClient, IMemoryStore
from src.core.prompt_builder import PromptBuilder
from src.shared.rag_config import get_rag_config

logger = logging.getLogger("CoAnalyst")

PANORAMIC_ROLES = ("abstract", "methodology", "experiments", "limitations")


class CoAnalystGem(BaseModel):
    summary: str
    evidence_id: str


class CoAnalystCaveat(BaseModel):
    caveat_type: Literal["direct_contradiction", "condition_narrowing", "metric_shift", "scope_boundary"]
    summary: str
    evidence_id: str


class CoAnalystOutput(BaseModel):
    gems: List[CoAnalystGem] = Field(default_factory=list)
    caveats: List[CoAnalystCaveat] = Field(default_factory=list)
    follow_up_question: str = ""


def _chunk_to_span(chunk: Dict[str, Any]) -> EvidenceSpan:
    meta = chunk.get("metadata") or {}
    text = chunk.get("text", "")
    paper_id = meta.get("paper_id") or chunk.get("paper_id") or "paper"
    doc_ver = meta.get("document_version") or chunk.get("document_version") or "v1"
    doc_path = meta.get("doc_path") or chunk.get("doc_path") or chunk.get("source", "")
    cid = str(chunk.get("chunk_id") or meta.get("chunk_id") or "chk")
    section_role = meta.get("section_role") or chunk.get("section_role") or "other"
    section_title = meta.get("section_title") or chunk.get("section_title") or ""
    extraction_method = meta.get("extraction_method") or chunk.get("extraction_method") or "pymupdf_bbox"
    end_off = min(len(text), 220)
    return EvidenceSpan(
        evidence_id=make_evidence_id(paper_id, doc_ver, cid, 0, end_off),
        paper_id=paper_id,
        document_version=doc_ver,
        doc_path=doc_path,
        section_role=section_role,
        section_title=section_title,
        chunk_id=cid,
        child_chunk_ids=(),
        page=int(chunk.get("page", 0)),
        start_offset=0,
        end_offset=end_off,
        verbatim_quote=text[:end_off],
        grounding_method="exact",
        extraction_method=extraction_method,
    )


class CoAnalystService:
    """Dịch vụ đồng phân tích bài báo với Local + Global Sweep trong trần token."""

    def __init__(
        self,
        hybrid_rag: Any = None,
        llm_client: Optional[ILLMClient] = None,
        memory_store: Optional[IMemoryStore] = None,
    ) -> None:
        self._rag = hybrid_rag
        self._llm = llm_client
        self._store = memory_store

    def collect_panoramic_spans(
        self,
        query: str,
        paper_id: Optional[str] = None,
        max_tokens: Optional[int] = None,
    ) -> List[EvidenceSpan]:
        """Thu thập bằng chứng Local (60% token) + Global Structural Sweep (40% token)."""
        if self._rag is None:
            return []
        cfg = get_rag_config().co_analyst
        budget_tokens = max_tokens or cfg.max_tokens
        local_char_budget = int(budget_tokens * cfg.local_ratio * 4)
        global_char_budget = int(budget_tokens * cfg.global_ratio * 4)

        local_chunks = self._rag.retrieve_context(query=query, top_k=5) or []
        global_chunks = self._fetch_global_chunks(paper_id)

        spans: List[EvidenceSpan] = []
        seen_cids: set[str] = set()
        self._pack_chunks_within_budget(local_chunks, local_char_budget, seen_cids, spans)
        self._pack_chunks_within_budget(global_chunks, global_char_budget, seen_cids, spans)
        return spans

    def _fetch_global_chunks(self, paper_id: Optional[str]) -> List[Dict[str, Any]]:
        try:
            neo4j = getattr(self._rag, "neo4j", None)
            if neo4j is not None and hasattr(neo4j, "get_panoramic_sections"):
                secs = neo4j.get_panoramic_sections(paper_id=paper_id)
                cids: List[str] = []
                for sec in secs:
                    if sec.get("chunk_ids"):
                        cids.append(sec["chunk_ids"][0])
                if cids and hasattr(self._rag, "qdrant"):
                    return self._rag.qdrant.get_chunks_by_ids(cids[:8])
        except Exception as e:
            logger.info("[CoAnalyst] Neo4j unavailable (%s) — fallback sang Qdrant section filter.", e)

        qdrant = getattr(self._rag, "qdrant", None)
        if qdrant is not None and hasattr(qdrant, "get_section_chunks"):
            return qdrant.get_section_chunks(paper_id=paper_id, section_roles=list(PANORAMIC_ROLES), limit=8)
        return []

    @staticmethod
    def _pack_chunks_within_budget(
        chunks: Sequence[Dict[str, Any]],
        char_budget: int,
        seen_cids: set[str],
        out_spans: List[EvidenceSpan],
    ) -> None:
        used = 0
        for ch in chunks:
            cid = str(ch.get("chunk_id") or ch.get("metadata", {}).get("chunk_id") or "")
            if cid and cid in seen_cids:
                continue
            txt_len = len(ch.get("text", ""))
            if used + txt_len > char_budget and out_spans:
                break
            if cid:
                seen_cids.add(cid)
            out_spans.append(_chunk_to_span(ch))
            used += txt_len

    def analyze(
        self,
        query: str,
        paper_id: Optional[str] = None,
        max_tokens: Optional[int] = None,
    ) -> CoAnalystOutput:
        """Chạy đồng phân tích và loại bỏ mọi điểm không gắn evidence_id hợp lệ."""
        spans = self.collect_panoramic_spans(query=query, paper_id=paper_id, max_tokens=max_tokens)
        if not spans or self._llm is None:
            return CoAnalystOutput(
                gems=[],
                caveats=[],
                follow_up_question="Chưa đủ bằng chứng hoặc LLM chưa sẵn sàng để đồng phân tích.",
            )

        valid_ids = {sp.evidence_id for sp in spans}
        spans_ctx = "\n".join(
            f"[{sp.evidence_id} | {sp.section_role} | tr.{sp.page}] {sp.verbatim_quote}"
            for sp in spans
        )
        traits = self._store.get_traits(status="active") if self._store else []
        profile_txt = PromptBuilder.format_cognitive_profile(traits)
        sys_p, usr_p = PromptBuilder.build_co_analyst_prompt(query, spans_ctx, profile_txt)

        raw = "".join(list(self._llm.generate(system_prompt=sys_p, user_prompt=usr_p, temperature=0.2))).strip()
        clean = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.IGNORECASE).strip()
        try:
            parsed = CoAnalystOutput.model_validate(json.loads(clean))
        except Exception as e:
            logger.warning("[CoAnalyst] Lỗi parse output: %s", e)
            return CoAnalystOutput(gems=[], caveats=[], follow_up_question="Bạn muốn đào sâu vào mục nào trước?")

        # Grounding Gate nghiêm ngặt: loại bỏ mọi item có evidence_id giả hoặc ngoài danh sách
        filtered_gems = [g for g in parsed.gems if g.evidence_id in valid_ids]
        filtered_caveats = [c for c in parsed.caveats if c.evidence_id in valid_ids]
        return CoAnalystOutput(
            gems=filtered_gems,
            caveats=filtered_caveats,
            follow_up_question=parsed.follow_up_question,
        )
