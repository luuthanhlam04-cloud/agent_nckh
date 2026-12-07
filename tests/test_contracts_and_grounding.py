"""
tests/test_contracts_and_grounding.py — Kiểm định EvidenceSpan, TextNormalize, Grounding Gate & Epistemic Logic.
"""
import dataclasses
import unicodedata
import unittest

from src.core.contracts.agent import EpistemicState, SourceHealth, WorkingState
from src.core.contracts.evidence import make_evidence_id
from src.core.contracts.scientific import ScientificClaim
from src.core.grounding import verify_and_build_span


class TestContractsAndGrounding(unittest.TestCase):
    def test_evidence_id_stable(self) -> None:
        id1 = make_evidence_id("2309.15217v2", "ver1", "chk_a", 10, 55)
        id2 = make_evidence_id("2309.15217v2", "ver1", "chk_a", 10, 55)
        id3 = make_evidence_id("2309.15217v2", "ver2", "chk_a", 10, 55)
        self.assertEqual(id1, id2)
        self.assertNotEqual(id1, id3)

    def test_span_frozen(self) -> None:
        span = verify_and_build_span(
            verbatim_quote="Direct Preference Optimization eliminates explicit reward modeling.",
            parent_text="Introduction. Direct Preference Optimization eliminates explicit reward modeling. Next.",
            paper_id="p1",
            document_version="v1",
            doc_path="02_Knowledge/p1.pdf",
            chunk_id="parent_1",
            page=2,
            section_role="methodology",
            section_title="3 Method",
        )
        self.assertIsNotNone(span)
        with self.assertRaises(dataclasses.FrozenInstanceError):
            span.page = 99  # type: ignore[misc]

    def test_exact_match_offsets_on_parent_text(self) -> None:
        parent = "Prefix text here. Our method achieves 91.4% accuracy on GSM8K under 8-shot prompting."
        quote = "Our method achieves 91.4% accuracy on GSM8K under 8-shot prompting."
        span = verify_and_build_span(
            verbatim_quote=quote,
            parent_text=parent,
            paper_id="p1",
            document_version="v1",
            doc_path="02_Knowledge/p1.pdf",
            chunk_id="parent_1",
            page=5,
            section_role="results",
            section_title="Experiments",
        )
        self.assertIsNotNone(span)
        self.assertEqual(span.grounding_method, "exact")
        self.assertEqual(parent[span.start_offset : span.end_offset], quote)

    def test_quote_spanning_two_child_chunks(self) -> None:
        child1 = "We combine hybrid dense vector search with structured graph paths "
        child2 = "to preserve explicit experimental assumptions across benchmark suites."
        parent = f"Context. {child1}{child2} End."
        quote = f"{child1}{child2}"
        span = verify_and_build_span(
            verbatim_quote=quote,
            parent_text=parent,
            paper_id="p1",
            document_version="v1",
            doc_path="02_Knowledge/p1.pdf",
            chunk_id="parent_2",
            child_chunk_ids=("child_1", "child_2"),
            page=3,
            section_role="methodology",
            section_title="Approach",
        )
        self.assertIsNotNone(span)
        self.assertEqual(span.child_chunk_ids, ("child_1", "child_2"))

    def test_nfc_vs_nfd_vietnamese(self) -> None:
        parent_nfc = unicodedata.normalize("NFC", "Nghiên cứu đề xuất phương pháp đồ thị tri thức cho tiếng Việt.")
        quote_nfd = unicodedata.normalize("NFD", "phương pháp đồ thị tri thức cho tiếng Việt")
        span = verify_and_build_span(
            verbatim_quote=quote_nfd,
            parent_text=parent_nfc,
            paper_id="p_vi",
            document_version="v1",
            doc_path="02_Knowledge/p_vi.pdf",
            chunk_id="p_vi_1",
            page=1,
            section_role="abstract",
            section_title="Tóm tắt",
        )
        self.assertIsNotNone(span)
        self.assertEqual(span.grounding_method, "normalized")

    def test_ligature_and_hyphenation(self) -> None:
        parent = "This ﬁrst experiment evaluates cross-\nlingual retrieval quality carefully."
        quote = "This first experiment evaluates crosslingual retrieval quality carefully."
        span = verify_and_build_span(
            verbatim_quote=quote,
            parent_text=parent,
            paper_id="p1",
            document_version="v1",
            doc_path="02_Knowledge/p1.pdf",
            chunk_id="p1",
            page=4,
            section_role="experiments",
            section_title="Experiments",
        )
        self.assertIsNotNone(span)
        self.assertEqual(span.grounding_method, "normalized")

    def test_fuzzy_labeled_not_exact(self) -> None:
        parent = "We evaluate the proposed pipeline over five multilingual benchmark datasets in zero-shot mode."
        quote = "We evaluate our proposed pipeline over five multilingual benchmark datasets in zero-shot mode"
        span = verify_and_build_span(
            verbatim_quote=quote,
            parent_text=parent,
            paper_id="p1",
            document_version="v1",
            doc_path="02_Knowledge/p1.pdf",
            chunk_id="p1",
            page=6,
            section_role="experiments",
            section_title="Experiments",
            fuzzy_min=0.90,
        )
        self.assertIsNotNone(span)
        self.assertEqual(span.grounding_method, "fuzzy")

    def test_fabricated_quote_rejected(self) -> None:
        parent = "Our model achieves 82% precision on HotpotQA."
        span = verify_and_build_span(
            verbatim_quote="This completely fabricated sentence outperforms every baseline by 99%.",
            parent_text=parent,
            paper_id="p1",
            document_version="v1",
            doc_path="02_Knowledge/p1.pdf",
            chunk_id="p1",
            page=1,
            section_role="results",
            section_title="Results",
        )
        self.assertIsNone(span)

    def test_page_mismatch_rejected(self) -> None:
        parent = "Dataset split is strictly 80/20."
        span = verify_and_build_span(
            verbatim_quote="Dataset split is strictly 80/20.",
            parent_text=parent,
            paper_id="p1",
            document_version="v1",
            doc_path="02_Knowledge/p1.pdf",
            chunk_id="p1",
            page=3,
            section_role="experiments",
            section_title="Setup",
            expected_page=7,
        )
        self.assertIsNone(span)

    def test_author_vs_agent_origin_separated(self) -> None:
        c1 = ScientificClaim(
            claim_id="c1",
            paper_id="p1",
            claim_text="Method scales linearly",
            claim_type="empirical_result",
            modality="demonstrates",
            conditions=("GSM8K",),
            limitations=(),
            evidence_id="ev_1",
            canonical_concept_ids=("dataset.gsm8k",),
            claim_origin="author_stated",
            extractor_version="m6-v1",
            grounding_verified=True,
        )
        c2 = ScientificClaim(
            claim_id="c2",
            paper_id="p1",
            claim_text="May fail on legal clauses",
            claim_type="limitation",
            modality="suggests",
            conditions=(),
            limitations=("Domain shift",),
            evidence_id="ev_1",
            canonical_concept_ids=(),
            claim_origin="agent_inferred",
            extractor_version="co-v1",
            grounding_verified=True,
        )
        self.assertNotEqual(c1.claim_origin, c2.claim_origin)

    def test_unavailable_source_never_known_false(self) -> None:
        ws = WorkingState(trace_id="t1", request_origin="user_text", goal_domain="personal_schedule")
        res = ws.record_fact("calendar_15h", EpistemicState.KNOWN_FALSE, SourceHealth.UNAVAILABLE, "google_primary")
        self.assertEqual(res[0], EpistemicState.UNKNOWN)

    def test_known_false_requires_fresh_and_scope(self) -> None:
        ws = WorkingState(trace_id="t2", request_origin="user_voice", goal_domain="personal_schedule")
        no_scope = ws.record_fact("cal1", EpistemicState.KNOWN_FALSE, SourceHealth.FRESH, "")
        self.assertEqual(no_scope[0], EpistemicState.UNKNOWN)
        valid = ws.record_fact("cal2", EpistemicState.KNOWN_FALSE, SourceHealth.FRESH, "google_calendar:primary")
        self.assertEqual(valid[0], EpistemicState.KNOWN_FALSE)
        self.assertEqual(valid[2], "google_calendar:primary")


if __name__ == "__main__":
    unittest.main()
