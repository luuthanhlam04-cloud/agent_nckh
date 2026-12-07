"""
tests/test_cognitive_profile_sync.py — Kiểm định đồng bộ 2 chiều User_Profile.md <-> SQLite & Consolidator Gating.
"""
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from src.core.contracts.memory import CognitiveTrait
from src.db.memory_store import SQLiteMemoryStore
from src.services.memory_consolidator import MemoryConsolidator
from src.services.profile_sync import ProfileSyncService


class TestCognitiveProfileSync(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.store = SQLiteMemoryStore(db_path=":memory:")
        self.md_path = self.tmp / "00_Cognitive_Profile" / "User_Profile.md"
        self.syncer = ProfileSyncService(self.store, str(self.md_path))
        self.consolidator = MemoryConsolidator(
            memory=None, memory_store=self.store, gemini_api_key="", profile_sync=self.syncer
        )

    def tearDown(self) -> None:
        self.store.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_crud_versioning(self) -> None:
        t1 = self.store.upsert_trait(CognitiveTrait("mem_001", "thinking_style", "Old text", "manual", 1))
        self.assertEqual(t1.version, 1)
        t2 = self.store.upsert_trait(CognitiveTrait("mem_001", "thinking_style", "New text", "manual", 1))
        self.assertEqual(t2.version, 2)
        self.assertTrue(self.store.mark_tombstone("mem_001"))
        self.assertEqual(self.store.get_trait("mem_001").status, "tombstone")

    def test_edit_keep_id_is_update_manual(self) -> None:
        self.store.upsert_trait(CognitiveTrait("mem_010", "thinking_style", "Original", "distilled", 1))
        self.syncer.sync()
        raw = self.md_path.read_text(encoding="utf-8")
        self.md_path.write_text(raw.replace("Original", "Edited by user"), encoding="utf-8")
        res = self.syncer.sync()
        self.assertEqual(res.updated, 1)
        updated = self.store.get_trait("mem_010")
        self.assertEqual(updated.statement, "Edited by user")
        self.assertEqual(updated.source, "manual")
        self.assertGreater(updated.version, 1)

    def test_new_line_gets_id(self) -> None:
        self.syncer.sync()
        raw = self.md_path.read_text(encoding="utf-8")
        raw = raw.replace("## 3. Research Taste\n", "## 3. Research Taste\n- Thích baseline ablation rõ ràng\n")
        self.md_path.write_text(raw, encoding="utf-8")
        res = self.syncer.sync()
        self.assertEqual(res.added, 1)
        after_md = self.md_path.read_text(encoding="utf-8")
        self.assertRegex(after_md, r"\[mem_[a-f0-9]+ \| manual \| v1\] Thích baseline ablation rõ ràng")

    def test_removed_line_tombstone(self) -> None:
        self.store.upsert_trait(CognitiveTrait("mem_rem", "research_taste", "Delete me", "manual", 1))
        self.syncer.sync()
        raw = "\n".join(l for l in self.md_path.read_text(encoding="utf-8").splitlines() if "mem_rem" not in l)
        self.md_path.write_text(raw + "\n", encoding="utf-8")
        res = self.syncer.sync()
        self.assertEqual(res.tombstoned, 1)
        self.assertEqual(self.store.get_trait("mem_rem").status, "tombstone")

    def test_checkbox_promotes_manual(self) -> None:
        self.store.upsert_trait(CognitiveTrait("mem_chk", "thinking_style", "Like formal proofs", "distilled", 1, status="pending_review"))
        self.syncer.sync()
        raw = self.md_path.read_text(encoding="utf-8")
        self.md_path.write_text(raw.replace("- [ ] [mem_chk", "- [x] [mem_chk"), encoding="utf-8")
        res = self.syncer.sync()
        self.assertEqual(res.promoted, 1)
        promoted = self.store.get_trait("mem_chk")
        self.assertEqual(promoted.status, "active")
        self.assertEqual(promoted.source, "manual")

    def test_consolidator_never_overwrites_manual_or_revives_tombstone(self) -> None:
        self.store.upsert_trait(CognitiveTrait("mem_man", "active_insight", "User manual truth", "manual", 1))
        self.store.upsert_trait(CognitiveTrait("mem_dead", "active_insight", "Deleted insight", "distilled", 1, status="tombstone"))
        self.consolidator.propose_traits(
            [
                {"memory_id": "mem_man", "block": "active_insight", "statement": "Machine override attempt"},
                {"memory_id": "mem_dead", "block": "active_insight", "statement": "Deleted insight"},
            ],
            session_day="2026-12-06",
        )
        self.assertEqual(self.store.get_trait("mem_man").statement, "User manual truth")
        self.assertEqual(self.store.get_trait("mem_dead").status, "tombstone")

    def test_core_block_goes_pending(self) -> None:
        self.consolidator.propose_traits(
            [{"block": "collaboration_attitude", "statement": "Always ask edge-case questions"}],
            session_day="2026-12-05",
        )
        # Even after a second day, core blocks MUST remain pending_review until user ticks [x]
        res = self.consolidator.propose_traits(
            [{"block": "collaboration_attitude", "statement": "Always ask edge-case questions"}],
            session_day="2026-12-06",
        )
        self.assertEqual(res[0].status, "pending_review")

    def test_insight_needs_two_days(self) -> None:
        day1 = self.consolidator.propose_traits(
            [{"block": "active_insight", "statement": "Focuses on RAG latency bottlenecks"}],
            session_day="2026-12-05",
        )
        self.assertEqual(day1[0].status, "pending_review")
        day1_repeat = self.consolidator.propose_traits(
            [{"block": "active_insight", "statement": "Focuses on RAG latency bottlenecks"}],
            session_day="2026-12-05",
        )
        self.assertEqual(day1_repeat[0].status, "pending_review")
        day2 = self.consolidator.propose_traits(
            [{"block": "active_insight", "statement": "Focuses on RAG latency bottlenecks"}],
            session_day="2026-12-06",
        )
        self.assertEqual(day2[0].status, "active")
        self.assertEqual(day2[0].source, "distilled")

    def test_mtime_guard_aborts_write(self) -> None:
        self.syncer.sync()
        stale_mtime = self.md_path.stat().st_mtime_ns - 10_000_000
        ok = self.syncer._atomic_write_if_unchanged("should abort", expected_mtime_ns=stale_mtime)
        self.assertFalse(ok)
        self.assertNotIn("should abort", self.md_path.read_text(encoding="utf-8"))

    def test_migration_idempotent(self) -> None:
        self.store.migrate_schema()
        self.store.migrate_schema()
        self.assertIsNotNone(self.store.get_traits())


if __name__ == "__main__":
    unittest.main()
