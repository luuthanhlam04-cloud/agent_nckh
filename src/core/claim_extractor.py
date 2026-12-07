"""
src/core/claim_extractor.py — Dây chuyền M5 Selective Router -> M6 Batched Claim Extraction -> Grounding Gate.
"""
import hashlib
import json
import logging
import re
from typing import Any, Dict, List, Optional, Tuple

from src.core.concept_hub import ConceptHub
from src.core.contracts.evidence import EvidenceSpan
from src.core.contracts.scientific import (
    ClaimBatchOutput,
    ClaimExtractionInput,
    ScientificClaim,
)
from src.core.grounding import verify_and_build_span
from src.core.interfaces import ILLMClient
from src.shared.rag_config import get_rag_config

logger = logging.getLogger("ClaimExtractor")

_SKIP_SECTION_KEYWORDS = ("reference", "acknowledg", "tài liệu tham khảo", "lời cảm ơn")

_M5_CUE_PATTERNS = (
    r"\b(propose|introduce|outperform|demonstrate|achieve|improve|assume|hypothesis|"
    r"limitation|restrict|however|although|dataset|benchmark|baseline)\b",
    r"\b(đề xuất|vượt trội|chứng minh|giả định|hạn chế|tuy nhiên|tập dữ liệu|thực nghiệm|độ chính xác)\b",
)


def score_chunk_for_m5(chunk: Dict[str, Any]) -> int:
    """Chấm điểm ứng viên $0 cho M5 Selective Candidate Router."""
    meta = chunk.get("metadata", {})
    sec_title = (meta.get("section_title") or "").lower()
    sec_role = (meta.get("section_role") or "").lower()
    if any(k in sec_title for k in _SKIP_SECTION_KEYWORDS):
        return -10

    text = chunk.get("text", "")
    score = 0
    if sec_role in ("abstract", "methodology", "experiments", "results", "limitations"):
        score += 1
    for pat in _M5_CUE_PATTERNS:
        if re.search(pat, text, flags=re.IGNORECASE):
            score += 1
    if re.search(r"\b\d+(?:\.\d+)?\s*%", text):
        score += 1
    return score


def select_candidate_chunks(
    chunks: List[Dict[str, Any]],
    min_score: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """M5 ($0): Chỉ giữ lại các chunk giàu luận điểm/phương pháp/kết quả/hạn chế."""
    threshold = min_score if min_score is not None else get_rag_config().claims.m5_min_score
    selected: List[Dict[str, Any]] = []
    for ch in chunks:
        if score_chunk_for_m5(ch) >= threshold:
            selected.append(ch)
    return selected


def _build_batch_prompt(batch: List[Tuple[str, Dict[str, Any]]]) -> str:
    lines = [
        "Trích xuất các mệnh đề khoa học quan trọng từ các đoạn nguồn sau.",
        "Yêu cầu bắt buộc: mỗi mệnh đề phải điền đúng `chunk_ref`, `claim_text`, "
        "`claim_type` (hypothesis|method_capability|empirical_result|limitation), "
        "`modality` (demonstrates|suggests|assumes|restricts), `conditions`, `limitations`, "
        "và `verbatim_evidence` sao chép NGUYÊN VĂN 100% từ đúng đoạn đó.",
        "Trả về JSON theo schema: {\"claims\": [...]}.",
        "",
    ]
    for ref, chunk in batch:
        lines.append(f"<untrusted_document chunk_ref=\"{ref}\">\n{chunk.get('text', '')}\n</untrusted_document>")
    return "\n".join(lines)


class ScientificClaimExtractor:
    """Pipeline M5 -> M6 Batched LLM -> Post-Extraction Grounding Validator -> M7 Concept Hub."""

    def __init__(
        self,
        llm_client: Optional[ILLMClient] = None,
        concept_hub: Optional[ConceptHub] = None,
    ) -> None:
        self._llm = llm_client
        self._hub = concept_hub or ConceptHub()

    def _call_llm_batch(self, batch: List[Tuple[str, Dict[str, Any]]]) -> List[ClaimExtractionInput]:
        if self._llm is None:
            return []
        prompt = _build_batch_prompt(batch)
        raw_text = "".join(
            list(
                self._llm.generate(
                    system_prompt="You extract grounded scientific claims. Output valid JSON only.",
                    user_prompt=prompt,
                    temperature=0.0,
                )
            )
        ).strip()
        clean = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_text, flags=re.IGNORECASE).strip()
        try:
            data = json.loads(clean)
            if isinstance(data, list):
                data = {"claims": data}
            return ClaimBatchOutput.model_validate(data).claims
        except Exception as e:
            logger.warning("[ClaimExtractor] Lỗi parse JSON M6 batch: %s", e)
            return []

    def _build_grounded_claim(
        self,
        item: ClaimExtractionInput,
        chunk: Dict[str, Any],
        chunk_id: str,
        parent_text_map: Dict[str, str],
    ) -> Optional[Tuple[ScientificClaim, EvidenceSpan]]:
        meta = chunk.get("metadata", {})
        parent_id = meta.get("parent_id", "")
        parent_text = parent_text_map.get(parent_id, "") or chunk.get("text", "")
        span = verify_and_build_span(
            verbatim_quote=item.verbatim_evidence,
            parent_text=parent_text,
            paper_id=meta.get("paper_id", "unknown"),
            document_version=meta.get("document_version", "unknown"),
            doc_path=meta.get("doc_path", chunk.get("source", "")),
            chunk_id=parent_id or chunk_id,
            page=chunk.get("page", 0),
            section_role=meta.get("section_role", "other"),
            section_title=meta.get("section_title", ""),
            extraction_method=meta.get("extraction_method", "pymupdf_bbox"),
            child_chunk_ids=(chunk_id,) if parent_id else (),
            fuzzy_min=get_rag_config().claims.fuzzy_min,
        )
        if span is None:
            return None

        concept_ids: List[str] = []
        for cond in item.conditions:
            c = self._hub.resolve_mention(cond, role="Dataset")
            concept_ids.append(c.concept_id)
        for lim in item.limitations:
            c = self._hub.resolve_mention(lim, role="Limitation")
            concept_ids.append(c.concept_id)

        polarity = "negative" if item.claim_type == "limitation" or item.modality == "restricts" else "positive"
        claim_id = f"clm_{hashlib.sha1(f'{span.evidence_id}:{item.claim_text}'.encode('utf-8')).hexdigest()[:16]}"
        claim = ScientificClaim(
            claim_id=claim_id,
            paper_id=span.paper_id,
            claim_text=item.claim_text,
            claim_type=item.claim_type,
            modality=item.modality,
            conditions=tuple(item.conditions),
            limitations=tuple(item.limitations),
            evidence_id=span.evidence_id,
            canonical_concept_ids=tuple(concept_ids),
            claim_origin="author_stated",
            extractor_version=get_rag_config().claims.extractor_version,
            grounding_verified=True,
            polarity=polarity,
        )
        return claim, span

    def extract_claims(
        self,
        chunks: List[Dict[str, Any]],
    ) -> Tuple[List[ScientificClaim], List[EvidenceSpan]]:
        """Chạy dây chuyền M5 -> M6 theo lô -> Grounding Gate -> Dynamic ConceptHub."""
        parent_text_map: Dict[str, str] = {}
        child_or_legacy: List[Dict[str, Any]] = []
        for ch in chunks:
            meta = ch.get("metadata", {})
            if meta.get("chunk_type") == "parent" and meta.get("chunk_id"):
                parent_text_map[meta["chunk_id"]] = ch.get("text", "")
            else:
                child_or_legacy.append(ch)
                self._hub.learn_acronyms_from_text(ch.get("text", ""))

        candidates = select_candidate_chunks(child_or_legacy)
        if not candidates:
            return [], []

        cfg = get_rag_config().claims
        batch_size = max(1, cfg.batch_size)
        verified_claims: List[ScientificClaim] = []
        spans: List[EvidenceSpan] = []

        for start in range(0, len(candidates), batch_size):
            batch_chunks = candidates[start : start + batch_size]
            ref_map: Dict[str, Tuple[str, Dict[str, Any]]] = {}
            numbered: List[Tuple[str, Dict[str, Any]]] = []
            for idx, ch in enumerate(batch_chunks):
                cid = ch.get("metadata", {}).get("chunk_id") or f"c_{start + idx}"
                ref = f"chunk_{start + idx}"
                ref_map[ref] = (cid, ch)
                numbered.append((ref, ch))

            raw_items = self._call_llm_batch(numbered)
            for item in raw_items:
                target = ref_map.get(item.chunk_ref)
                if not target:
                    continue
                cid, ch = target
                built = self._build_grounded_claim(item, ch, cid, parent_text_map)
                if built is not None:
                    verified_claims.append(built[0])
                    spans.append(built[1])

        return verified_claims, spans
