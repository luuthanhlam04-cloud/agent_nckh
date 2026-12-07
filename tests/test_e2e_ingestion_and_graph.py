"""
tests/test_e2e_ingestion_and_graph.py — E2E Acceptance Tests 1, 2 & 6.
Kiểm chứng luồng xuyên suốt: Inbox -> Quarantine/ParseGate -> Qdrant/Neo4j Dual-Write ->
M5-M7 Claims + ConceptHub -> CrossPaper + Canvas + Literature Note -> Crash Recovery & Reindex Swap.
"""
import asyncio
import gc
import hashlib
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict, List

import fitz
from docx import Document

from src.core.claim_extractor import ScientificClaimExtractor
from src.core.concept_hub import ConceptHub
from src.core.contracts.scientific import CanonicalConcept, ScientificClaim
from src.core.coordinator import RequestCoordinator
from src.core.grounding import verify_and_build_span
from src.db.hybrid_rag import HybridRAG
from src.db.memory_store import SQLiteMemoryStore
from src.db.qdrant_manager import QdrantManager
from src.services.cross_paper import CrossPaperService
from src.services.document_ingestion_service import DocumentIngestionService
from src.services.obsidian_note_writer import ObsidianNoteWriter
from src.utils.watchdog_listener import InboxWatcher
from tools.reindex import run_reindex


class _DeterministicLocalEmbedder:
    model_name = "det-local-64"
    dimension = 64

    def warmup(self) -> None:
        pass

    def _vec(self, text: str) -> List[float]:
        h = hashlib.sha256((text or "").encode("utf-8")).digest()
        vals = [((b - 128) / 128.0) for b in h] * 2
        return vals[:64]

    def embed_query(self, text: str) -> List[float]:
        return self._vec(text)

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        return [self._vec(t) for t in texts]


class _InMemoryNeo4j:
    def __init__(self, fail_writes: bool = False) -> None:
        self.fail_writes = fail_writes
        self.papers: Dict[str, Dict[str, Any]] = {}
        self.sections: Dict[str, Dict[str, Any]] = {}
        self.chunks: Dict[str, Dict[str, Any]] = {}
        self.concepts: Dict[str, CanonicalConcept] = {}
        self.claims: Dict[str, ScientificClaim] = {}
        self.cleaned_runs: List[tuple[str, str]] = []

    def upsert_node(self, node_type: str, name: str, properties: Dict[str, Any], qdrant_chunk_ids=None) -> str:
        if self.fail_writes:
            raise ConnectionError("Neo4j Aura unreachable")
        rec = {"name": name, "qdrant_chunk_ids": list(qdrant_chunk_ids or []), **properties}
        if node_type == "Paper":
            self.papers[name] = rec
        elif node_type == "Section":
            self.sections[name] = rec
        elif node_type == "Chunk":
            self.chunks[name] = rec
        return name

    def upsert_relationship(self, *args, **kwargs) -> None:
        if self.fail_writes:
            raise ConnectionError("Neo4j Aura unreachable")

    def verify_paper_exists(self, paper_name: str) -> bool:
        if self.fail_writes:
            raise ConnectionError("Neo4j Aura unreachable")
        return paper_name in self.papers

    def delete_paper_graph(self, paper_name: str) -> int:
        if self.fail_writes:
            raise ConnectionError("Neo4j Aura unreachable")
        self.papers.pop(paper_name, None)
        removed = len([k for k in self.chunks if k.startswith("Chunk::")])
        for k in [k for k in list(self.sections) if k.startswith(f"{paper_name}::")]:
            self.sections.pop(k, None)
        self.chunks.clear()
        return removed

    def cleanup_stale_paper_chunks(self, paper_name: str, reindex_run_id: str) -> int:
        self.cleaned_runs.append((paper_name, reindex_run_id))
        stale = [k for k, v in self.chunks.items() if v.get("reindex_run_id") != reindex_run_id]
        for k in stale:
            self.chunks.pop(k, None)
        return len(stale)

    def upsert_canonical_concept(self, concept: CanonicalConcept, qdrant_chunk_ids=None) -> str:
        if self.fail_writes:
            raise ConnectionError("Neo4j Aura unreachable")
        self.concepts[concept.concept_id] = concept
        return concept.concept_id

    def upsert_scientific_claim(self, claim: ScientificClaim, span: Any) -> str:
        if self.fail_writes:
            raise ConnectionError("Neo4j Aura unreachable")
        self.claims[claim.claim_id] = claim
        return claim.claim_id

    def query_scientific_claims(self, topic=None, paper_ids=None, limit=40) -> List[ScientificClaim]:
        return list(self.claims.values())[:limit]

    def query_entity_chunk_ids(self, keyword: str, **_kw) -> List[str]:
        return []

    def close(self) -> None:
        pass


class _StubClaimLLM:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail

    def generate(self, system_prompt: str = "", user_prompt: str = "", **_kw):
        if self.fail:
            raise RuntimeError("LLM quota exceeded")
        m_ref = user_prompt.split('chunk_ref="')[1].split('"')[0] if 'chunk_ref="' in user_prompt else "chunk_0"
        m_body = user_prompt.split(f'chunk_ref="{m_ref}">\n')[1].split("\n</untrusted_document>")[0]
        quote = m_body.strip().splitlines()[0][:120]
        is_neg = "fails on legalqa" in m_body.lower()
        payload = {
            "claims": [
                {
                    "chunk_ref": m_ref,
                    "claim_text": "DPO drops accuracy on LegalQA" if is_neg else "DPO improves alignment on GSM8K",
                    "claim_type": "limitation" if is_neg else "empirical_result",
                    "modality": "restricts" if is_neg else "demonstrates",
                    "conditions": ["LegalQA"] if is_neg else ["GSM8K"],
                    "limitations": ["Domain shift"] if is_neg else [],
                    "verbatim_evidence": quote,
                }
            ]
        }
        yield json.dumps(payload, ensure_ascii=False)

    def close(self) -> None:
        pass


def _make_two_col_pdf(path: Path, body_left: str, body_right: str) -> None:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((36, 50), "1. Methodology", fontsize=16)
    page.insert_text((36, 80), body_left, fontsize=10)
    page.insert_text((320, 50), "2. Experiments", fontsize=16)
    page.insert_text((320, 80), body_right, fontsize=10)
    doc.save(str(path))
    doc.close()


class TestE2EIngestionAndGraph(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="e2e_ing_"))
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))
        self.vault = self.tmp / "Vault"
        (self.vault / "01_Inbox").mkdir(parents=True)
        (self.vault / "02_Knowledge").mkdir(parents=True)
        self.store = SQLiteMemoryStore(db_path=str(self.tmp / "mem.db"))
        self.addCleanup(self.store.close)
        self.qdrant_dir = str(self.tmp / "qdrant_live")
        self.embedder = _DeterministicLocalEmbedder()
        self.neo4j = _InMemoryNeo4j()
        self.qdrant = QdrantManager(storage_path=self.qdrant_dir, embedding=self.embedder)
        self.rag = HybridRAG(qdrant=self.qdrant, neo4j=self.neo4j, memory_store=self.store)
        self.addCleanup(lambda: (self.rag.close(), gc.collect()))

    def test_e2e_1_full_ingestion_quarantine_idempotency_and_grounding(self) -> None:
        pdf_ok = self.vault / "01_Inbox" / "paper_dpo.pdf"
        _make_two_col_pdf(
            pdf_ok,
            "Direct Preference Optimization outperforms PPO without explicit reward modeling in our experiments.",
            "Direct Preference Optimization improves alignment accuracy by 6.4% on GSM8K benchmarks across trials.",
        )
        docx_ok = self.vault / "01_Inbox" / "notes_method.docx"
        doc = Document()
        doc.add_heading("Abstract", level=1)
        doc.add_paragraph("Retrieval augmented generation anchors generation using verified vector chunks on disk.")
        doc.save(str(docx_ok))

        pdf_bad = self.vault / "01_Inbox" / "corrupt_scan.pdf"
        pdf_bad.write_bytes(b"%PDF-1.4\n\x00\xff\xfeCORRUPT_BINARY_STREAM")

        hub = ConceptHub(embed_func=self.embedder.embed_query, store=self.store)
        svc = DocumentIngestionService(
            self.rag, self.store, _StubClaimLLM(), str(self.vault), concept_hub=hub
        )
        watcher = InboxWatcher(
            str(self.vault / "01_Inbox"),
            str(self.vault / "02_Knowledge"),
            hybrid_rag=self.rag,
            on_document_ingested=svc.ingest_parsed_document,
        )

        async def _run_all() -> None:
            for p in (pdf_ok, docx_ok, pdf_bad):
                await watcher._handle_new_file(str(p))

        asyncio.run(_run_all())

        # File hỏng phải vào 01_Inbox/_failed kèm .error.log
        failed_dir = self.vault / "01_Inbox" / "_failed"
        self.assertTrue((failed_dir / "corrupt_scan.pdf").exists())
        self.assertTrue((failed_dir / "corrupt_scan.pdf.error.log").exists())
        # File hợp lệ chuyển sang 02_Knowledge & được index không trùng lặp
        moved_pdf = self.vault / "02_Knowledge" / "paper_dpo.pdf"
        self.assertTrue(moved_pdf.exists())
        pts_first = self.qdrant.count_points()
        self.assertGreater(pts_first, 0)
        self.assertGreater(len(self.neo4j.claims), 0)

        # Nạp lại cùng tài liệu -> deterministic UUIDv5 -> 0 chunk trùng
        dup_copy = self.vault / "01_Inbox" / "paper_dpo.pdf"
        shutil.copy2(moved_pdf, dup_copy)
        from src.utils.parser import parse_with_quality_gate

        chunks, report = parse_with_quality_gate(str(moved_pdf))
        svc.ingest_parsed_document(str(moved_pdf), chunks, report)
        self.assertEqual(self.qdrant.count_points(), pts_first)

        # Kiểm chứng GroundingVerifier nhận quote đúng và từ chối quote sai trang / bịa
        p_txt = chunks[0]["text"]
        s_role = chunks[0]["metadata"].get("section_role", "methodology")
        s_title = chunks[0]["metadata"].get("section_title", "Methodology")
        ok_span = verify_and_build_span(p_txt[:80], p_txt, "paper_dpo", "v1", str(moved_pdf), "c1", page=chunks[0]["page"], section_role=s_role, section_title=s_title)
        bad_page = verify_and_build_span(p_txt[:80], p_txt, "paper_dpo", "v1", str(moved_pdf), "c1", page=99, section_role=s_role, section_title=s_title, expected_page=1)
        bad_quote = verify_and_build_span("Completely fabricated sentence 99%", p_txt, "paper_dpo", "v1", str(moved_pdf), "c1", page=1, section_role=s_role, section_title=s_title)
        self.assertIsNotNone(ok_span)
        self.assertIsNone(bad_page)
        self.assertIsNone(bad_quote)

    def test_e2e_2_bilingual_concepts_cross_paper_and_llm_failure_resilience(self) -> None:
        hub = ConceptHub(embed_func=self.embedder.embed_query, store=self.store)
        seed = CanonicalConcept(concept_id="method.dpo", role="Method", preferred_en="Direct Preference Optimization", alt_labels=["DPO", "Tối ưu ưu tiên trực tiếp"], status="canonical")
        hub.register_seed_concept(seed)
        resolved_vi = hub.resolve_mention("Tối ưu ưu tiên trực tiếp", role="Method")
        self.assertEqual(resolved_vi.concept_id, "method.dpo")

        # 6 claims từ 6 paper EN+VI khác nhau dùng chung concept -> đối chiếu qua RequestCoordinator
        for idx, (pid, mod, pol, cond) in enumerate(
            [
                ("paper_en_1", "demonstrates", "positive", ("GSM8K",)),
                ("paper_en_2", "restricts", "negative", ("LegalQA",)),
                ("paper_vi_3", "restricts", "negative", ("GSM8K",)),
                ("paper_en_4", "demonstrates", "positive", ("MMLU",)),
                ("paper_en_5", "demonstrates", "positive", ("GSM8K",)),
                ("paper_vi_6", "restricts", "negative", ()),
            ],
            start=1,
        ):
            self.neo4j.claims[f"clm_{idx}"] = ScientificClaim(
                claim_id=f"clm_{idx}", paper_id=pid, claim_text=f"Claim {idx} on DPO",
                claim_type="empirical_result" if pol == "positive" else "limitation",
                modality=mod, conditions=cond, limitations=(), evidence_id=f"ev_{idx}",
                canonical_concept_ids=("method.dpo",), claim_origin="author_stated",
                extractor_version="m6-v1", grounding_verified=True, polarity=pol,
            )

        coord = RequestCoordinator(
            orchestrator=object(),
            memory=None,
            cross_paper=CrossPaperService(vault_path=str(self.vault)),
            hybrid_rag=self.rag,
        )
        out = "".join(coord.process({"intent": "compare_papers", "query": "DPO alignment", "request_origin": "user_text"}))
        self.assertIn("condition_divergence", out)
        self.assertIn("direct_contradiction", out)
        self.assertIn("ev_1", out)
        canvas_files = list((self.vault / "05_Research_Journal" / "Canvases").glob("*.canvas"))
        self.assertEqual(len(canvas_files), 1)

        # LLM extraction thất bại KHÔNG được làm hỏng ingestion RAG & Obsidian Note
        svc_fail = DocumentIngestionService(
            self.rag, self.store, _StubClaimLLM(fail=True), str(self.vault),
            concept_hub=hub, note_writer=ObsidianNoteWriter(str(self.vault)),
        )
        pdf2 = self.vault / "02_Knowledge" / "fallback_paper.pdf"
        _make_two_col_pdf(pdf2, "Fallback paper content stays searchable in Qdrant even when LLM fails.", "Experiments pass.")
        from src.utils.parser import parse_with_quality_gate

        chs, rpt = parse_with_quality_gate(str(pdf2))
        res = svc_fail.ingest_parsed_document(str(pdf2), chs, rpt)
        self.assertGreater(res["chunks_stored"], 0)
        self.assertEqual(res["claims_extracted"], 0)
        self.assertTrue(os.path.exists(res["note_path"]))

    def test_e2e_6_dual_write_recovery_delete_and_reindex_rollback(self) -> None:
        # 1) Qdrant OK, Neo4j fail -> pending_graph_sync -> Neo4j phục hồi -> reconcile
        self.neo4j.fail_writes = True
        chunks = [
            {
                "text": "Graph synchronization recovery ensures zero drift across local vector and cloud graph.",
                "source": str(self.vault / "02_Knowledge" / "sync_doc.pdf"),
                "page": 1,
                "metadata": {"paper_id": "sync_doc", "section_title": "Intro", "section_role": "abstract"},
            }
        ]
        res1 = self.rag.ingest_document_dual_write(chunks)
        self.assertEqual(res1["neo4j_status"], "PENDING_SYNC")
        self.assertEqual(len(self.store.list_pending_graph_sync()), 1)

        self.neo4j.fail_writes = False
        rec_stats = self.rag.reconcile_pending_graph_sync()
        self.assertEqual(rec_stats["synced"], 1)
        self.assertEqual(len(self.store.list_pending_graph_sync()), 0)
        self.assertTrue(self.neo4j.verify_paper_exists(chunks[0]["source"]))

        # 2) Delete document khi Neo4j rớt -> ghi pending DELETE -> reconcile xóa sạch
        self.neo4j.fail_writes = True
        del_res = self.rag.delete_document("sync_doc", chunks[0]["source"])
        self.assertEqual(del_res["neo4j_status"], "PENDING_SYNC")
        self.neo4j.fail_writes = False
        rec_del = self.rag.reconcile_pending_graph_sync()
        self.assertEqual(rec_del["synced"], 1)
        self.assertFalse(self.neo4j.verify_paper_exists(chunks[0]["source"]))

        # 3) Reindex staging crash giữa chừng KHÔNG làm hỏng live index
        pdf_live = self.vault / "02_Knowledge" / "live.pdf"
        _make_two_col_pdf(pdf_live, "Live production knowledge stays untouched if staging crashes.", "All experimental runs stay safe.")
        from src.utils.parser import parse_with_quality_gate

        live_chunks, _ = parse_with_quality_gate(str(pdf_live))
        self.rag.ingest_document_dual_write(live_chunks)
        self.rag.close()
        gc.collect()

        def _crash_midway(*_a) -> None:
            raise RuntimeError("Simulated power loss during staging reindex")

        rc_fail = run_reindex(
            confirm=True, knowledge_dir=self.vault / "02_Knowledge",
            qdrant_path=self.qdrant_dir, neo4j_manager=self.neo4j,
            embedding=self.embedder, on_batch_ingested=_crash_midway,
        )
        self.assertEqual(rc_fail, 1)

        # Live index vẫn nguyên vẹn và reindex thành công sau đó dọn stale Neo4j chunks
        rc_ok = run_reindex(
            confirm=True, knowledge_dir=self.vault / "02_Knowledge",
            qdrant_path=self.qdrant_dir, neo4j_manager=self.neo4j, embedding=self.embedder,
        )
        self.assertEqual(rc_ok, 0)
        self.assertGreater(len(self.neo4j.cleaned_runs), 0)


if __name__ == "__main__":
    unittest.main()
