"""
src/services/document_ingestion_service.py — Dịch vụ Nạp Tri thức Layer 2 cho InboxWatcher.
Chạy: Dual-Write Qdrant/Neo4j -> ParseQualityGate -> ClaimExtractor M5-M7 -> ConceptHub -> ObsidianNoteWriter.
Lỗi LLM extraction hoặc Neo4j offline KHÔNG làm hỏng luồng nạp RAG cơ bản.
"""
import hashlib
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.core.claim_extractor import ScientificClaimExtractor
from src.core.concept_hub import ConceptHub
from src.core.contracts.evidence import EvidenceSpan, ParseQualityReport
from src.core.contracts.scientific import CanonicalConcept, ScientificClaim
from src.services.obsidian_note_writer import ObsidianNoteWriter

logger = logging.getLogger("DocumentIngestionService")


class DocumentIngestionService:
    """Điều phối chuỗi nạp tri thức khoa học đầy đủ mà vẫn giữ tách tầng Clean Architecture."""

    def __init__(
        self,
        hybrid_rag: Any,
        memory_store: Any = None,
        llm_client: Any = None,
        vault_path: Optional[str] = None,
        concept_hub: Optional[ConceptHub] = None,
        claim_extractor: Optional[ScientificClaimExtractor] = None,
        note_writer: Optional[ObsidianNoteWriter] = None,
    ) -> None:
        self._rag = hybrid_rag
        self._store = memory_store
        self._hub = concept_hub or ConceptHub(store=memory_store)
        self._extractor = claim_extractor or ScientificClaimExtractor(
            llm_client=llm_client, concept_hub=self._hub
        )
        self._note_writer = note_writer or (ObsidianNoteWriter(vault_path) if vault_path else None)

    def _collect_concepts(self, claims: List[ScientificClaim]) -> List[CanonicalConcept]:
        seen: set[str] = set()
        out: List[CanonicalConcept] = []
        for clm in claims:
            for cid in clm.canonical_concept_ids:
                if cid in seen:
                    continue
                seen.add(cid)
                concept = self._hub.get_concept(cid)
                if concept is not None:
                    out.append(concept)
        return out

    def _persist_claims_and_concepts(
        self,
        paper_id: str,
        claims: List[ScientificClaim],
        spans: List[EvidenceSpan],
        concepts: List[CanonicalConcept],
    ) -> int:
        neo4j = getattr(self._rag, "neo4j", None)
        if neo4j is None or (not claims and not concepts):
            return 0
        spans_by_id = {sp.evidence_id: sp for sp in spans}
        saved = 0
        try:
            for concept in concepts:
                neo4j.upsert_canonical_concept(concept)
            for clm in claims:
                sp = spans_by_id.get(clm.evidence_id)
                if sp is not None:
                    neo4j.upsert_scientific_claim(clm, sp)
                    saved += 1
        except Exception as exc:
            logger.warning("[DocIngest] Neo4j claims fallback -> pending_graph_sync: %s", exc)
            if self._store is not None and hasattr(self._store, "enqueue_graph_sync"):
                sync_id = f"clm_{hashlib.sha1(paper_id.encode('utf-8')).hexdigest()[:16]}"
                self._store.enqueue_graph_sync(
                    sync_id=sync_id,
                    operation="UPSERT",
                    paper_id=paper_id,
                    payload={"source_name": paper_id, "paper_id": paper_id, "claims_count": len(claims)},
                    last_error=str(exc),
                )
        return saved

    def ingest_parsed_document(
        self,
        file_path: str,
        chunks: List[Dict[str, Any]],
        quality_report: ParseQualityReport,
    ) -> Dict[str, Any]:
        """Nạp tài liệu đã parse + quality gate vào RAG, Claim Graph và Obsidian Literature Note."""
        if not chunks:
            return {"status": "empty", "chunks_stored": 0, "claims_extracted": 0}

        rag_res = self._rag.ingest_document_dual_write(chunks)
        paper_id = chunks[0].get("metadata", {}).get("paper_id") or Path(file_path).stem

        claims: List[ScientificClaim] = []
        spans: List[EvidenceSpan] = []
        concepts: List[CanonicalConcept] = []
        if quality_report.passed_gate:
            try:
                claims, spans = self._extractor.extract_claims(chunks)
                concepts = self._collect_concepts(claims)
            except Exception as exc:
                logger.warning("[DocIngest] Lỗi ClaimExtractor M5-M7 (giữ nguyên RAG cơ bản): %s", exc)

        claims_saved = self._persist_claims_and_concepts(paper_id, claims, spans, concepts)

        note_path = ""
        if self._note_writer is not None:
            try:
                written = self._note_writer.write_note(
                    paper_id=paper_id,
                    title=Path(file_path).stem,
                    doc_path=file_path,
                    claims=claims,
                    spans=spans,
                    concepts=concepts,
                    quality_report=quality_report,
                )
                note_path = str(written)
            except Exception as exc:
                logger.warning("[DocIngest] Lỗi ghi Obsidian Literature Note: %s", exc)

        return {
            **rag_res,
            "paper_id": paper_id,
            "claims_extracted": len(claims),
            "claims_saved_neo4j": claims_saved,
            "concepts_linked": len(concepts),
            "note_path": note_path,
        }
