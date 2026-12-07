"""
tests/test_planner_coanalyst_crosspaper.py — Kiểm định ToolRegistry, Idempotency, CoAnalyst & CrossPaper.
"""
import ast
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.core.contracts.agent import InfoDomain, SourceHealth, ToolOperator, WorkingState
from src.core.contracts.evidence import EvidenceSpan
from src.core.contracts.scientific import ScientificClaim
from src.core.tool_registry import ToolRegistry
from src.db.memory_store import SQLiteMemoryStore
from src.services.co_analyst import CoAnalystService
from src.services.cross_paper import CrossPaperService, compare_claim_pair
from src.services.daily.workspace_service import CalendarEventSchema, create_calendar_event
from src.services.docx_exporter import DocxExporter

ROOT_DIR = Path(__file__).resolve().parent.parent


class _DummyCoAnalystLLM:
    def __init__(self, payload: dict) -> None:
        self.payload = payload

    def generate(self, **_kw):
        yield json.dumps(self.payload, ensure_ascii=False)


class TestPlannerCoAnalystCrossPaper(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.store = SQLiteMemoryStore(db_path=":memory:")
        self.registry = ToolRegistry()

    def tearDown(self) -> None:
        self.store.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_domain_to_source_mapping_and_cost_tiebreak(self) -> None:
        cases: list[tuple[InfoDomain, bool, str]] = [
            ("user_preference", False, "memory_read"),
            ("personal_schedule", False, "calendar_read"),
            ("live_web", False, "web_search"),
            ("paper_vault", False, "hybrid_rag"),
        ]
        for domain, write_flag, expected in cases:
            ws = WorkingState("t1", "user_text", domain)
            plan = self.registry.plan(ws, prefer_write=write_flag)
            self.assertEqual(plan.steps[-1].operator_name, expected)

    def test_precondition_inserts_one_step_and_depth_limit_2(self) -> None:
        ws = WorkingState("t2", "user_text", "report_export")
        plan = self.registry.plan(ws, prefer_write=True)
        self.assertEqual([s.operator_name for s in plan.steps], ["hybrid_rag", "docx_export"])
        self.assertIn("hybrid_rag -> docx_export", plan.format_summary())

        # Depth limit 1 fails when precondition missing
        shallow = self.registry.plan(ws, prefer_write=True, max_depth=1)
        self.assertEqual(shallow.steps, ())
        self.assertNotEqual(shallow.blocked_reason, "")

    def test_system_origin_blocked_for_side_effects(self) -> None:
        ws = WorkingState("t_sys", "system", "personal_schedule")
        plan = self.registry.plan(ws, prefer_write=True)
        self.assertEqual(plan.steps, ())
        self.assertIn("User-Origin Invariant", plan.blocked_reason)

    def test_calendar_ledger_dedup_and_orphan_pending_reconciles(self) -> None:
        inserted = []

        class _FakeEventsAPI:
            def __init__(self, existing_items=None):
                self._existing = existing_items or []
                self._last_op = "list"

            def list(self, **_kw):
                self._last_op = "list"
                return self

            def insert(self, body, **_kw):
                self._last_op = "insert"
                inserted.append(body)
                return self

            def execute(self):
                if self._last_op == "insert":
                    return {"id": f"evt_{len(inserted)}"}
                return {"items": self._existing}

        class _FakeService:
            def __init__(self, existing=None):
                self._api = _FakeEventsAPI(existing)

            def events(self):
                return self._api

        schema = CalendarEventSchema(title="Họp NCKH", date_iso="2026-12-08", time_iso="15:00:00")
        msg1 = create_calendar_event(
            "đặt lịch Họp NCKH 15h 2026-12-08",
            memory_store=self.store,
            extractor_fn=lambda _t: schema,
            service_factory=lambda: _FakeService(),
        )
        self.assertIn("Đã tạo lịch", msg1)
        self.assertEqual(len(inserted), 1)

        # Second call with same dedup_key hits COMPLETED ledger -> zero new insert
        msg2 = create_calendar_event(
            "đặt lịch Họp NCKH 15h 2026-12-08",
            memory_store=self.store,
            extractor_fn=lambda _t: schema,
            service_factory=lambda: _FakeService(),
        )
        self.assertIn("đã được tạo trước đó", msg2)
        self.assertEqual(len(inserted), 1)

        # Orphan PENDING reconciled against Calendar window
        orphan_schema = CalendarEventSchema(title="Seminar Lab", date_iso="2026-12-09", time_iso="10:00:00")
        from src.services.daily.workspace_service import _make_calendar_dedup_key

        dkey = _make_calendar_dedup_key("Seminar Lab", "2026-12-09", "10:00:00")
        self.store.record_side_effect_pending(dkey, "calendar_write", {})
        msg3 = create_calendar_event(
            "Seminar Lab",
            memory_store=self.store,
            extractor_fn=lambda _t: orphan_schema,
            service_factory=lambda: _FakeService(existing=[{"id": "evt_existing", "summary": "Seminar Lab"}]),
        )
        self.assertIn("bỏ qua tạo trùng", msg3)
        self.assertEqual(self.store.get_side_effect(dkey).status, "COMPLETED")

    def test_docx_atomic_on_crash(self) -> None:
        class _FakeOrch:
            def run(self, **_kw):
                yield "# Title\n\nBody text for report."

            def get_last_sources(self):
                return ["paper.pdf"]

        exp = DocxExporter(orchestrator=_FakeOrch())
        # Verify happy path creates real file and cleans tmp
        out_path, msg = exp.export("GraphRAG", output_dir=str(self.tmp))
        self.assertTrue(os.path.exists(out_path))
        self.assertFalse(os.path.exists(f"{out_path}.tmp.docx"))
        self.assertIn("GraphRAG", msg)

        # Verify crash inside _save_doc_atomic cleans up .tmp.docx
        with patch("os.replace", side_effect=OSError("disk full")):
            failed_path = exp._build_docx("FailTest", "content", [], output_dir=str(self.tmp))
        self.assertIsNone(failed_path)
        self.assertEqual(list(self.tmp.glob("*.tmp.docx")), [])

    def test_sweep_budget_60_40_fallback_and_evidence_drop(self) -> None:
        class _FakeQdrant:
            def get_section_chunks(self, paper_id, section_roles, limit=8):
                return [
                    {"chunk_id": "g_lim", "text": "Limitation text about compute bottleneck.", "page": 8, "metadata": {"paper_id": "p1", "section_role": "limitations", "section_title": "Limitations"}}
                ]

        class _BrokenNeo4j:
            def get_panoramic_sections(self, paper_id=None):
                raise ConnectionError("Neo4j offline")

        class _FakeRag:
            qdrant = _FakeQdrant()
            neo4j = _BrokenNeo4j()

            def retrieve_context(self, query, top_k=5):
                return [
                    {"chunk_id": "l_meth", "text": "Proposed method uses DPO.", "page": 3, "metadata": {"paper_id": "p1", "section_role": "methodology", "section_title": "Method"}}
                ]

        svc = CoAnalystService(hybrid_rag=_FakeRag(), memory_store=self.store)
        spans = svc.collect_panoramic_spans("DPO", paper_id="p1", max_tokens=200)
        roles = {sp.section_role for sp in spans}
        self.assertIn("methodology", roles)
        self.assertIn("limitations", roles)

        # Valid evidence kept; fabricated evidence_id dropped!
        valid_ev = spans[0].evidence_id
        llm = _DummyCoAnalystLLM({
            "gems": [
                {"summary": "Real gem", "evidence_id": valid_ev},
                {"summary": "Fake gem", "evidence_id": "ev_nonexistent_999"},
            ],
            "caveats": [
                {"caveat_type": "condition_narrowing", "summary": "Narrow dataset", "evidence_id": valid_ev},
                {"caveat_type": "metric_shift", "summary": "Fake caveat", "evidence_id": "ev_bad"},
            ],
            "follow_up_question": "Thử dataset tiếng Việt chứ?",
        })
        svc_with_llm = CoAnalystService(hybrid_rag=_FakeRag(), llm_client=llm, memory_store=self.store)
        out = svc_with_llm.analyze("DPO", paper_id="p1")
        self.assertEqual([g.summary for g in out.gems], ["Real gem"])
        self.assertEqual(len(out.caveats), 1)
        self.assertEqual(out.caveats[0].caveat_type, "condition_narrowing")

    def test_cross_paper_condition_rules(self) -> None:
        base = dict(claim_type="empirical_result", evidence_id="ev1", canonical_concept_ids=("method.dpo",), claim_origin="author_stated", extractor_version="m6-v1", grounding_verified=True)
        c_pos = ScientificClaim(claim_id="a", paper_id="p1", claim_text="DPO wins", modality="demonstrates", conditions=("GSM8K",), limitations=(), polarity="positive", **base)
        c_div = ScientificClaim(claim_id="b", paper_id="p2", claim_text="DPO drops", modality="restricts", conditions=("LegalQA",), limitations=(), polarity="negative", **base)
        c_con = ScientificClaim(claim_id="c", paper_id="p3", claim_text="DPO loses on GSM8K", modality="restricts", conditions=("GSM8K",), limitations=(), polarity="negative", **base)
        c_und = ScientificClaim(claim_id="d", paper_id="p4", claim_text="DPO limited", modality="restricts", conditions=(), limitations=(), polarity="negative", **base)

        self.assertEqual(compare_claim_pair(c_pos, c_div).relation, "condition_divergence")
        self.assertEqual(compare_claim_pair(c_pos, c_con).relation, "direct_contradiction")
        self.assertEqual(compare_claim_pair(c_pos, c_und).relation, "undetermined")

        cross_svc = CrossPaperService(vault_path=str(self.tmp))
        comps, canvas_path = cross_svc.compare_claims([c_pos, c_div, c_con], topic="DPO", export_canvas=True)
        self.assertTrue(len(comps) >= 2)
        self.assertTrue(canvas_path and os.path.exists(canvas_path))

    def test_no_inline_prompts_outside_builder_in_refactored_services(self) -> None:
        for rel in ("src/services/memory_consolidator.py", "src/services/daily/workspace_service.py"):
            src = (ROOT_DIR / rel).read_text(encoding="utf-8")
            self.assertIn("PromptBuilder", src)
            self.assertNotIn("_REDUCE_SYSTEM_PROMPT", src)


if __name__ == "__main__":
    unittest.main()
