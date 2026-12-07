"""
tests/test_architecture_safety.py — Kiểm định kiến trúc hướng tâm, Cypher Whitelist & User-Origin Invariant.
"""
import ast
import unittest
from pathlib import Path

from rules.dependency_map import get_layer
from src.core.contracts.agent import RequestOrigin, WorkingState
from src.db.neo4j_manager import Neo4jManager, validate_node_label, validate_rel_type

ROOT_DIR = Path(__file__).resolve().parent.parent


class TestArchitectureSafety(unittest.TestCase):
    def test_infrastructure_layer_registered(self) -> None:
        self.assertEqual(get_layer("c:/app/src/infrastructure/llm/gemini_client.py"), 3)
        self.assertEqual(get_layer("c:/app/src/infrastructure/tts/edge_tts_provider.py"), 3)
        self.assertFalse((ROOT_DIR / "src" / "api").exists())

    def test_core_does_not_import_infrastructure(self) -> None:
        core_dir = ROOT_DIR / "src" / "core"
        for py_file in core_dir.rglob("*.py"):
            tree = ast.parse(py_file.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module:
                    self.assertFalse(
                        node.module.startswith("src.infrastructure") or node.module.startswith("src.db"),
                        f"Layer violation in {py_file.name}: {node.module}",
                    )
                elif isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertFalse(
                            alias.name.startswith("src.infrastructure") or alias.name.startswith("src.db"),
                            f"Layer violation in {py_file.name}: {alias.name}",
                        )

    def test_cypher_rejects_unknown_label(self) -> None:
        mgr = Neo4jManager()
        with self.assertRaises(ValueError):
            mgr.upsert_node(node_type="ArbitraryUnknownLabel", name="x", properties={})
        with self.assertRaises(ValueError):
            validate_rel_type("DROP_ALL_GRAPHS")

    def test_cypher_rejects_label_with_injection_payload(self) -> None:
        with self.assertRaises(ValueError):
            validate_node_label("Concept) DETACH DELETE n //")
        with self.assertRaises(ValueError):
            validate_rel_type("USES]->(n) DELETE n //")

    def test_working_state_system_origin_and_epistemic_guards(self) -> None:
        from src.core.contracts.agent import EpistemicState, SourceHealth

        ws = WorkingState(trace_id="t1", request_origin="system", goal_domain="paper_vault")
        self.assertEqual(ws.request_origin, "system")
        res = ws.record_fact("cal", EpistemicState.KNOWN_FALSE, SourceHealth.UNAVAILABLE, "primary")
        self.assertEqual(res[0], EpistemicState.UNKNOWN)

    def test_no_code_path_parses_llm_output_into_tool_call(self) -> None:
        llm_dispatch_markers = ("function_calls", "tool_calls")
        for py_file in (ROOT_DIR / "src" / "core").rglob("*.py"):
            src = py_file.read_text(encoding="utf-8")
            for marker in llm_dispatch_markers:
                self.assertNotIn(marker, src, f"Unexpected dynamic LLM tool dispatch in {py_file.name}")


if __name__ == "__main__":
    unittest.main()
