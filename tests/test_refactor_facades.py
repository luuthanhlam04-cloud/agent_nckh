"""
tests/test_refactor_facades.py — Kiểm định phẫu thuật Strangler-Fig Facade & ngưỡng kích thước AST.
"""
import ast
import os
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QTimer  # noqa: F401
from PyQt6.QtWidgets import QApplication

ROOT_DIR = Path(__file__).resolve().parent.parent
_APP = QApplication.instance() or QApplication([])


class TestRefactorFacades(unittest.TestCase):
    def test_spotlight_exports_window_and_hotkey(self) -> None:
        from src.ui.spotlight import GlobalHotkeyWorker, SpotlightWindow

        self.assertTrue(hasattr(SpotlightWindow, "_setup_tts_player"))
        self.assertTrue(hasattr(SpotlightWindow, "_cleanup_tts_file"))
        self.assertTrue(hasattr(GlobalHotkeyWorker, "stop_listening"))

    def test_hybrid_rag_exports_5_symbols_used_by_tools(self) -> None:
        from src.db.hybrid_rag import (
            GRAPH_RESULT_SCORE_BOOST,
            QDRANT_COLLECTION_NAME,
            QDRANT_PATH,
            EmbeddingDimensionMismatch,
            HybridRAG,
            Neo4jManager,
            QdrantManager,
        )

        self.assertIsNotNone(HybridRAG)
        self.assertIsNotNone(QdrantManager)
        self.assertIsNotNone(Neo4jManager)
        self.assertEqual(QDRANT_COLLECTION_NAME, "scholar_knowledge")
        self.assertTrue(isinstance(QDRANT_PATH, str))
        self.assertIsNotNone(EmbeddingDimensionMismatch)
        self.assertGreater(GRAPH_RESULT_SCORE_BOOST, 0.0)

    def test_split_files_under_line_budget(self) -> None:
        targets = [
            ROOT_DIR / "src" / "ui" / "spotlight.py",
            ROOT_DIR / "src" / "ui" / "tts_controller.py",
            ROOT_DIR / "src" / "ui" / "voice_controller.py",
            ROOT_DIR / "src" / "db" / "hybrid_rag.py",
            ROOT_DIR / "src" / "db" / "qdrant_manager.py",
            ROOT_DIR / "src" / "db" / "neo4j_manager.py",
        ]
        for path in targets:
            text = path.read_text(encoding="utf-8")
            lines = text.splitlines()
            max_file = 600 if path.name == "spotlight.py" else 500
            self.assertLessEqual(len(lines), max_file, f"{path.name} exceeds {max_file} lines ({len(lines)})")
            tree = ast.parse(text)
            for node in ast.walk(tree):
                if isinstance(node, ast.ClassDef) and node.end_lineno:
                    self.assertLessEqual(
                        node.end_lineno - node.lineno,
                        500,
                        f"{path.name}:{node.name} exceeds 500 lines",
                    )
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.end_lineno:
                    self.assertLessEqual(
                        node.end_lineno - node.lineno,
                        80,
                        f"{path.name}:{node.name} exceeds 80 lines",
                    )

    def test_no_behavior_signal_change(self) -> None:
        from src.ui.spotlight import SpotlightWindow
        from src.ui.workers import AIWorker, GlobalHotkeyWorker, TTSWorker, VoiceWorker

        self.assertTrue(hasattr(SpotlightWindow, "sig_vad_stopped"))
        self.assertTrue(hasattr(SpotlightWindow, "sig_audio_level"))
        for sig in ("sig_chunk", "sig_sentence", "sig_finished", "sig_engine", "sig_error"):
            self.assertTrue(hasattr(AIWorker, sig))
        for sig in ("sig_chunk_ready", "sig_done"):
            self.assertTrue(hasattr(TTSWorker, sig))
        self.assertTrue(hasattr(VoiceWorker, "sig_finished"))
        for sig in ("sig_toggle", "sig_voice", "sig_ptt_start", "sig_ptt_stop"):
            self.assertTrue(hasattr(GlobalHotkeyWorker, sig))


if __name__ == "__main__":
    unittest.main()
