"""
tests/test_obsidian_outputs.py — Kiểm định Literature Note managed region, YAML preservation & Canvas JSON.
"""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from src.core.contracts.evidence import EvidenceSpan, ParseQualityReport
from src.core.contracts.scientific import CanonicalConcept, ScientificClaim
from src.services.canvas_exporter import CanvasExporter
from src.services.obsidian_note_writer import MANAGED_END, MANAGED_START, ObsidianNoteWriter


class TestObsidianOutputs(unittest.TestCase):
    def setUp(self) -> None:
        self.vault = Path(tempfile.mkdtemp())
        self.writer = ObsidianNoteWriter(str(self.vault))
        self.canvas = CanvasExporter(str(self.vault))

    def tearDown(self) -> None:
        shutil.rmtree(self.vault, ignore_errors=True)

    def _sample_objects(self):
        doc_path = str(self.vault / "02_Knowledge" / "2309.15217v2.pdf")
        span = EvidenceSpan(
            evidence_id="ev_abc",
            paper_id="2309.15217v2",
            document_version="v1",
            doc_path=doc_path,
            section_role="methodology",
            section_title="Method",
            chunk_id="par_1",
            child_chunk_ids=("ch_1",),
            page=6,
            start_offset=0,
            end_offset=32,
            verbatim_quote="We propose fine-grained checks.",
            grounding_method="exact",
            extraction_method="pymupdf_bbox",
        )
        claim = ScientificClaim(
            claim_id="clm_1",
            paper_id="2309.15217v2",
            claim_text="Fine-grained checks reduce hallucination.",
            claim_type="method_capability",
            modality="demonstrates",
            conditions=("FEVER",),
            limitations=(),
            evidence_id="ev_abc",
            canonical_concept_ids=("method.fine_grained_check",),
            claim_origin="author_stated",
            extractor_version="m6-v1",
            grounding_verified=True,
        )
        concept = CanonicalConcept(
            concept_id="method.fine_grained_check",
            role="Method",
            preferred_en="Fine-Grained Verification",
            alt_labels=["Kiểm định chi tiết"],
            status="canonical",
        )
        report = ParseQualityReport("2309.15217v2", True, 0.99, True, (), True)
        return doc_path, span, claim, concept, report

    def test_note_yaml_wikilinks_pdf_link_and_user_preservation(self) -> None:
        doc_path, span, claim, concept, report = self._sample_objects()
        note_path = self.writer.write_note(
            paper_id="2309.15217v2",
            title="FactScore Study",
            doc_path=doc_path,
            claims=[claim],
            spans=[span],
            concepts=[concept],
            quality_report=report,
            gems=["Breaks long generations into atomic facts"],
            caveats=["Assumes Wikipedia covers target entity"],
        )
        raw = note_path.read_text(encoding="utf-8")
        self.assertIn("ds_paper_id: 2309.15217v2", raw)
        self.assertIn("[[Fine-Grained Verification]]", raw)
        self.assertIn("[[02_Knowledge/2309.15217v2.pdf#page=6|tr. 6]]", raw)
        self.assertIn(MANAGED_START, raw)
        self.assertIn(MANAGED_END, raw)

        # User adds custom YAML key and custom notes outside managed region
        edited = raw.replace("title: FactScore Study", "title: FactScore Study\nmy_rating: 5/5")
        edited = edited + "\n## Ghi chú riêng của tôi\n- Ý tưởng dùng cho NCKH luật đất đai.\n"
        note_path.write_text(edited, encoding="utf-8")

        # Re-generate note
        self.writer.write_note(
            paper_id="2309.15217v2",
            title="FactScore Study",
            doc_path=doc_path,
            claims=[claim],
            spans=[span],
            concepts=[concept],
            quality_report=report,
        )
        final_raw = note_path.read_text(encoding="utf-8")
        self.assertIn("my_rating: 5/5", final_raw)
        self.assertIn("## Ghi chú riêng của tôi", final_raw)
        self.assertIn("Ý tưởng dùng cho NCKH luật đất đai.", final_raw)

    def test_canvas_json_schema_valid(self) -> None:
        out_path = self.canvas.export_comparison_canvas(
            topic="GraphRAG Alignment",
            papers=[
                {"paper_id": "p1", "title": "Paper A", "summary": "91% on GSM8K"},
                {"paper_id": "p2", "title": "Paper B", "summary": "72% on LegalQA"},
            ],
            comparisons=[
                {"paper_a": "p1", "paper_b": "p2", "relation": "condition_divergence", "reason": "Khác tập dataset"}
            ],
        )
        self.assertTrue(out_path.exists())
        data = json.loads(out_path.read_text(encoding="utf-8"))
        self.assertEqual(len(data["nodes"]), 2)
        self.assertEqual(len(data["edges"]), 1)
        self.assertEqual(data["edges"][0]["color"], "3")


if __name__ == "__main__":
    unittest.main()
