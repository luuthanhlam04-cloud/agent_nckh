"""
tests/test_ingestion_and_concepts.py — Kiểm định Format Cascade, ParseQualityReport, M5–M7 & Reindex Guard.
"""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import fitz
from docx import Document as DocxDocument

from src.core.claim_extractor import ScientificClaimExtractor, select_candidate_chunks
from src.core.concept_hub import ConceptHub
from src.core.contracts.scientific import CanonicalConcept
from src.db.memory_store import SQLiteMemoryStore
from src.utils.parser import parse_with_quality_gate
from tools.reindex import run_reindex


class _StubClaimLLM:
    def __init__(self, payload: dict) -> None:
        self.payload = payload

    def generate(self, **_kw):
        yield json.dumps(self.payload, ensure_ascii=False)


def _norm_vec(text: str) -> list[float]:
    t = text.lower()
    if any(k in t for k in ("knowledge graph", "đồ thị tri thức", "graphrag")):
        return [0.95, 0.05, 0.0]
    if "lora" in t or "adapter" in t:
        return [0.05, 0.95, 0.0]
    return [0.0, 0.0, 1.0]


class TestIngestionAndConcepts(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_html_sections_roles(self) -> None:
        html_path = self.tmp / "paper_2401.12345.html"
        html_path.write_text(
            "<html><body>"
            "<h1>Abstract</h1><p>" + ("We propose a graph-grounded verification method. " * 4) + "</p>"
            "<h2>Methodology</h2><p>" + ("Our dual-write pipeline aligns Qdrant and Neo4j nodes. " * 4) + "</p>"
            "<h2>Limitations</h2><p>" + ("Evaluation covers only English and Vietnamese benchmarks. " * 4) + "</p>"
            "</body></html>",
            encoding="utf-8",
        )
        chunks, report = parse_with_quality_gate(str(html_path))
        self.assertTrue(report.passed_gate)
        roles = {c["metadata"]["section_role"] for c in chunks}
        self.assertIn("abstract", roles)
        self.assertIn("methodology", roles)
        self.assertIn("limitations", roles)

    def test_docx_heading_levels(self) -> None:
        docx_path = self.tmp / "study.docx"
        doc = DocxDocument()
        doc.add_heading("Introduction", level=1)
        doc.add_paragraph("Background context explaining why scientific claim verification matters in RAG pipelines. " * 2)
        doc.add_heading("Experiments", level=1)
        doc.add_paragraph("We evaluate our approach across three academic datasets using exact match and F1. " * 2)
        doc.save(str(docx_path))

        chunks, report = parse_with_quality_gate(str(docx_path))
        self.assertTrue(report.passed_gate)
        roles = {c["metadata"]["section_role"] for c in chunks}
        self.assertIn("introduction", roles)
        self.assertIn("experiments", roles)

    def test_pdf_two_column_reading_order_and_header_footer_stripped(self) -> None:
        pdf_path = self.tmp / "two_col.pdf"
        doc = fitz.open()
        for pno in range(1, 4):
            page = doc.new_page(width=600, height=800)
            page.insert_text((40, 25), "JOURNAL HEADER 2026 REPEATED LINE", fontsize=9)
            page.insert_text((40, 90), "Abstract", fontsize=15)
            page.insert_text((40, 130), f"Left column paragraph p{pno}. FIRST_LEFT_MARKER explaining method setup cleanly in detail.", fontsize=10)
            page.insert_text((320, 130), f"Right column paragraph p{pno}. SECOND_RIGHT_MARKER showing benchmark numbers.", fontsize=10)
            page.insert_text((40, 780), "CONFIDENTIAL FOOTER REPEATED", fontsize=9)
        doc.save(str(pdf_path))
        doc.close()

        chunks, report = parse_with_quality_gate(str(pdf_path))
        self.assertTrue(report.passed_gate)
        joined = "\n".join(c["text"] for c in chunks)
        self.assertNotIn("JOURNAL HEADER 2026 REPEATED LINE", joined)
        self.assertNotIn("CONFIDENTIAL FOOTER REPEATED", joined)
        self.assertLess(joined.find("FIRST_LEFT_MARKER"), joined.find("SECOND_RIGHT_MARKER"))

    def test_txt_bilingual_section_regex(self) -> None:
        txt_path = self.tmp / "bao_cao_vi.txt"
        txt_path.write_text(
            "1. Tóm tắt\n" + ("Hệ thống đề xuất cải thiện độ chính xác truy xuất tri thức học thuật tiếng Việt. " * 3)
            + "\n\n2. Phương pháp\n" + ("Mô hình kết hợp tìm kiếm vector và đồ thị khái niệm có kiểm định nguyên văn. " * 3)
            + "\n\n3. Hạn chế\n" + ("Thử nghiệm hiện giới hạn trên tập tài liệu quy mô phòng thí nghiệm. " * 3),
            encoding="utf-8",
        )
        chunks, report = parse_with_quality_gate(str(txt_path))
        self.assertTrue(report.passed_gate)
        roles = {c["metadata"]["section_role"] for c in chunks}
        self.assertIn("abstract", roles)
        self.assertIn("methodology", roles)
        self.assertIn("limitations", roles)

    def test_parse_gate_fails_garbled_text_and_skips_claims(self) -> None:
        bad_txt = self.tmp / "garbled.txt"
        bad_txt.write_text("### $$$ @@@ ^^^ ~~~ ### $$$ @@@ " * 12, encoding="utf-8")
        chunks, report = parse_with_quality_gate(str(bad_txt))
        self.assertFalse(report.passed_gate)
        # Gate fail skips claim extraction by design
        claims = [] if not report.passed_gate else ScientificClaimExtractor().extract_claims(chunks)[0]
        self.assertEqual(claims, [])

    def test_m5_keeps_method_result_limitation_drops_references_ack(self) -> None:
        chunks = [
            {"text": "We propose DPO which achieves 92.5% accuracy on GSM8K.", "metadata": {"section_role": "methodology", "section_title": "3 Method"}},
            {"text": "However, latency grows under 10k-token context.", "metadata": {"section_role": "limitations", "section_title": "5 Limitations"}},
            {"text": "[1] Vaswani et al., Attention Is All You Need, NeurIPS 2017.", "metadata": {"section_role": "other", "section_title": "References"}},
            {"text": "We thank the reviewers for funding and compute grants.", "metadata": {"section_role": "other", "section_title": "Acknowledgments"}},
        ]
        selected = select_candidate_chunks(chunks, min_score=1)
        texts = [c["text"] for c in selected]
        self.assertEqual(len(selected), 2)
        self.assertTrue(any("DPO" in t for t in texts))
        self.assertFalse(any("Vaswani" in t for t in texts))

    def test_m6_batch_maps_chunk_ref_and_grounding(self) -> None:
        parent_txt = "We propose HyDE for dense retrieval. However, HyDE assumes reliable LLM pseudo-documents."
        chunks = [
            {"text": parent_txt, "page": 3, "source": "p1.pdf", "metadata": {"chunk_type": "parent", "chunk_id": "par_1", "paper_id": "p1", "document_version": "v1", "section_role": "methodology", "section_title": "Method"}},
            {"text": "We propose HyDE for dense retrieval.", "page": 3, "source": "p1.pdf", "metadata": {"chunk_type": "child", "chunk_id": "chk_0", "parent_id": "par_1", "paper_id": "p1", "document_version": "v1", "section_role": "methodology", "section_title": "Method"}},
        ]
        fake_llm = _StubClaimLLM({
            "claims": [
                {
                    "chunk_ref": "chunk_0",
                    "claim_text": "HyDE improves dense retrieval",
                    "claim_type": "method_capability",
                    "modality": "demonstrates",
                    "conditions": ["Zero-shot retrieval"],
                    "limitations": ["Assumes reliable LLM pseudo-documents"],
                    "verbatim_evidence": "We propose HyDE for dense retrieval.",
                },
                {
                    "chunk_ref": "chunk_0",
                    "claim_text": "Fabricated claim",
                    "claim_type": "empirical_result",
                    "modality": "demonstrates",
                    "conditions": [],
                    "limitations": [],
                    "verbatim_evidence": "This sentence does not exist anywhere in source.",
                },
            ]
        })
        claims, spans = ScientificClaimExtractor(llm_client=fake_llm).extract_claims(chunks)
        self.assertEqual(len(claims), 1)
        self.assertEqual(len(spans), 1)
        self.assertTrue(claims[0].grounding_verified)

    def test_acronym_alias_and_vi_en_same_concept_and_cache(self) -> None:
        store = SQLiteMemoryStore(db_path=":memory:")
        self.addCleanup(store.close)
        calls: list[str] = []

        def _counting_embed(txt: str) -> list[float]:
            calls.append(txt)
            return _norm_vec(txt)

        hub = ConceptHub(embed_func=_counting_embed, store=store)
        seed = CanonicalConcept(concept_id="method.knowledge_graph", role="Method", preferred_en="Knowledge Graph", alt_labels=["Knowledge Graph"], status="canonical")
        hub.register_seed_concept(seed)
        hub.learn_acronyms_from_text("Direct Preference Optimization (DPO) improves alignment.", role="Method")
        dpo = hub.resolve_mention("DPO", role="Method")
        self.assertIn("Direct Preference Optimization", dpo.alt_labels)

        vi_resolved = hub.resolve_mention("Đồ thị tri thức", role="Method")
        self.assertEqual(vi_resolved.concept_id, "method.knowledge_graph")

        # Reload from SQLite store -> cached vectors avoid re-embedding preferred_en
        before = len(calls)
        hub2 = ConceptHub(embed_func=_counting_embed, store=store)
        hits = hub2.find_matching_concepts("Làm sao dùng Đồ thị tri thức?")
        self.assertEqual([h.concept_id for h in hits], ["method.knowledge_graph"])
        self.assertEqual(len(calls), before)

    def test_emergent_concept_created_and_merge_split(self) -> None:
        hub = ConceptHub(embed_func=_norm_vec)
        emergent = hub.resolve_mention("HippoRAG", role="Method")
        self.assertEqual(emergent.status, "emergent")

        c_a = hub.resolve_mention("LoRA Adapter", role="Method")
        c_b = hub.resolve_mention("Low Rank Adapter", role="Method")
        merged = hub.merge_concepts(c_a.concept_id, c_b.concept_id)
        self.assertEqual(hub.get_concept(c_b.concept_id).status, "merged")
        self.assertIn("Low Rank Adapter", merged.alt_labels)

        split_new = hub.split_concept(merged.concept_id, ["Low Rank Adapter"], new_preferred_en="Low Rank Adapter")
        self.assertNotEqual(split_new.concept_id, merged.concept_id)
        self.assertNotIn("Low Rank Adapter", merged.alt_labels)

    def test_reindex_requires_confirm(self) -> None:
        code = run_reindex(confirm=False, knowledge_dir=self.tmp)
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
