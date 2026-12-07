"""
tests/test_voice_orchestrator_fixes.py — Kiểm định sửa 6 lỗi Voice/MainThread/Orchestrator & doc_path sau move.
"""
import asyncio
import collections
import os
import shutil
import struct
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

from src.core.conversation_memory import ConversationMemory
from src.core.orchestrator import ReActOrchestrator
from src.core.semantic_interceptor import SemanticInterceptor
from src.ui.spotlight import SpotlightWindow
from src.ui.voice_controller import VoiceController
from src.ui.voice_engine import AUDIO_CHUNK_FRAMES, VoiceRecorder
from src.utils.watchdog_listener import InboxWatcher

_APP = QApplication.instance() or QApplication([])


def _fake_pcm_frame(val: int = 0) -> bytes:
    return struct.pack(f"<{AUDIO_CHUNK_FRAMES}h", *([val] * AUDIO_CHUNK_FRAMES))


class _FakeDummyVAD:
    def __init__(self, speech_sequence: list[bool]) -> None:
        self._seq = list(speech_sequence)

    def reset(self) -> None:
        pass

    def is_speech(self, data: bytes) -> bool:
        # Unpack first sample so earcon (>1500) vs speech (>50) vs noise works deterministically
        sample = struct.unpack("<h", data[:2])[0]
        if self._seq:
            return self._seq.pop(0)
        return abs(sample) >= 50


class _FakeRecorder:
    def __init__(self) -> None:
        self.started = False
        self._on_chunk = None

    def start_recording(self) -> None:
        self.started = True

    def stop_recording(self) -> bytes:
        return b"\x00" * 32000

    def cleanup(self) -> None:
        pass


class _FakeLLM:
    def __init__(self, reply: str = "OK") -> None:
        self.reply = reply
        self.calls: list[tuple[str, str]] = []

    def generate(self, system_prompt: str, user_prompt: str, **_kwargs):
        self.calls.append((system_prompt, user_prompt))
        yield self.reply

    def close(self) -> None:
        pass


class TestVoiceOrchestratorFixes(unittest.TestCase):
    def _build_stub_recorder(self, speech_seq: list[bool], on_speech_start=None) -> tuple[VoiceRecorder, list[bytes]]:
        rec = VoiceRecorder.__new__(VoiceRecorder)
        rec._pa = None
        rec._stream = None
        rec._frames = []
        rec._is_recording = True
        rec._on_silence_detected = None
        pushed: list[bytes] = []
        rec._on_chunk = pushed.append
        rec._on_level = None
        rec._on_speech_start = on_speech_start
        rec._ignore_initial_ms = 150
        rec._vad = _FakeDummyVAD(speech_seq)
        rec._pre_buffer = collections.deque(maxlen=16)
        return rec, pushed

    def test_vad_mode_creates_live_stt_after_250ms(self) -> None:
        started_flag = []
        # 5 frames ignored (150ms) + 9 speech frames (270ms >= 250ms)
        rec, pushed = self._build_stub_recorder([True] * 14, on_speech_start=lambda: started_flag.append(True))
        state = {
            "max_silence_frames": 50,
            "min_speech_frames": 8,
            "ignore_frames": 5,
            "max_total_frames": 200,
            "silence_count": 0,
            "speech_count": 0,
            "elapsed_frames": 0,
            "has_spoken": False,
        }
        for _ in range(14):
            rec._process_vad_frame(_fake_pcm_frame(100), state)
        self.assertEqual(started_flag, [True])
        self.assertGreater(len(pushed), 0)

    def test_vad_noise_under_250ms_no_session(self) -> None:
        started_flag = []
        # 5 ignored frames never reach VAD; then 4 speech frames (< 8 = 250ms) + silence
        seq = [True] * 4 + [False] * 5
        rec, pushed = self._build_stub_recorder(seq, on_speech_start=lambda: started_flag.append(True))
        state = {
            "max_silence_frames": 50,
            "min_speech_frames": 8,
            "ignore_frames": 5,
            "max_total_frames": 200,
            "silence_count": 0,
            "speech_count": 0,
            "elapsed_frames": 0,
            "has_spoken": False,
        }
        for i in range(14):
            val = 100 if i < 9 else 0
            rec._process_vad_frame(_fake_pcm_frame(val), state)
        self.assertEqual(started_flag, [])
        self.assertEqual(pushed, [])

    def test_hotkey_starts_mic_immediately(self) -> None:
        win = SpotlightWindow()
        self.addCleanup(win.cleanup)
        fake_rec = _FakeRecorder()
        win._voice_ctrl._voice_recorder = fake_rec
        win.toggle_voice_recording()
        self.assertTrue(fake_rec.started)
        self.assertTrue(win._voice_ctrl.is_recording)
        self.assertFalse(hasattr(win, "_waiting_for_greeting"))

    def test_mic_ignores_first_150ms(self) -> None:
        # First 5 frames (150ms) carry loud earcon (val=2000), next 5 frames are silence (val=0)
        rec, pushed = self._build_stub_recorder([])
        state = {
            "max_silence_frames": 50,
            "min_speech_frames": 4,
            "ignore_frames": 5,
            "max_total_frames": 200,
            "silence_count": 0,
            "speech_count": 0,
            "elapsed_frames": 0,
            "has_spoken": False,
        }
        for i in range(10):
            rec._process_vad_frame(_fake_pcm_frame(2000 if i < 5 else 0), state)
        self.assertFalse(state["has_spoken"])
        self.assertEqual(pushed, [])

    def test_intercept_fast_no_network(self) -> None:
        embed_spy = MagicMock(return_value=[0.1] * 4)
        interceptor = SemanticInterceptor(embed_func=embed_spy)
        for _ in range(50):
            if interceptor._status in ("READY", "DEGRADED"):
                break
            time.sleep(0.01)
        embed_spy.reset_mock()
        res, mode = interceptor.intercept_fast("mấy giờ rồi")
        self.assertEqual(mode, "fast")
        self.assertIn(":", str(res))
        res_unknown, mode_unknown = interceptor.intercept_fast("giải thích Direct Preference Optimization")
        self.assertIsNone(res_unknown)
        self.assertIsNone(mode_unknown)
        self.assertEqual(embed_spy.call_count, 0)

    def test_embedding_called_once_per_turn(self) -> None:
        calls: list[str] = []

        def _embed(txt: str) -> list[float]:
            calls.append(txt)
            # Orthogonal vectors for user query vs anchor phrases -> routes to research_query with query_vector
            if "giả định" in txt.lower():
                return [0.0, 0.0, 1.0]
            return [1.0, 0.0, 0.0]

        interceptor = SemanticInterceptor(embed_func=_embed)
        for _ in range(50):
            if interceptor._is_ready:
                break
            time.sleep(0.01)
        base_calls = len(calls)
        res, mode = interceptor.intercept_semantic("phương pháp này có giả định gì?")
        v_cached = interceptor.get_cached_vector("  PHƯƠNG pháp này có giả định gì? ")
        self.assertEqual(mode, "router")
        self.assertEqual(len(calls) - base_calls, 1)
        self.assertIsNotNone(v_cached)
        self.assertIn("query_vector", res)

    def test_fast_track_futures_parallel(self) -> None:
        class _SlowRag:
            def retrieve_context(self, **_kw):
                time.sleep(0.25)
                return [{"text": "ctx", "source": "a.pdf", "page": 1}]

        def _slow_web(_q: str) -> str:
            time.sleep(0.25)
            return "web"

        orch = ReActOrchestrator(hybrid_rag=_SlowRag(), worker=_FakeLLM("ok"))
        from src.core.orchestrator_config import get_config_for_intent

        t0 = time.perf_counter()
        out = "".join(
            orch._run_fast_track(
                "giá vàng hôm nay",
                config=get_config_for_intent("daily_task"),
                web_fetcher=_slow_web,
            )
        )
        elapsed = time.perf_counter() - t0
        self.assertEqual(out, "ok")
        self.assertLess(elapsed, 0.42)

    def test_fast_track_timeout_marks_unavailable(self) -> None:
        class _HangRag:
            def retrieve_context(self, **_kw):
                time.sleep(0.6)
                return [{"text": "late", "source": "a.pdf", "page": 1}]

        orch = ReActOrchestrator(hybrid_rag=_HangRag(), worker=_FakeLLM("fallback"))
        from src.core.orchestrator_config import get_config_for_intent

        out = "".join(
            orch._run_fast_track(
                "chào bạn",
                config=get_config_for_intent("daily_task"),
                timeout_sec=0.05,
            )
        )
        self.assertEqual(out, "fallback")

    def test_generate_receives_conversation_history(self) -> None:
        from src.core.orchestrator import SelfCritiqueResult

        class _ProceedCritique:
            def evaluate(self, **_kw):
                return SelfCritiqueResult(
                    relevance_score=9.0,
                    answerability_score=9.0,
                    missing_information="",
                    action_required="proceed",
                )

        llm = _FakeLLM("trả lời")
        mem = ConversationMemory(max_size=4)
        mem.add("Câu hỏi cũ về DPO", "Câu trả lời cũ về DPO")
        orch = ReActOrchestrator(hybrid_rag=None, worker=llm, critique_agent=_ProceedCritique(), memory=mem)
        list(orch.run("Hỏi tiếp về RLHF", intent="research_query"))
        combined_prompts = "\n".join(u for _, u in llm.calls)
        self.assertIn("Câu hỏi cũ về DPO", combined_prompts)

    def test_worker_engine_removed(self) -> None:
        import src.core.orchestrator as orch_mod

        self.assertFalse(hasattr(orch_mod, "WorkerEngine"))
        self.assertFalse(hasattr(SpotlightWindow, "_on_speculative_partial"))

    def test_payload_doc_path_exists_after_move(self) -> None:
        tmp_dir = tempfile.mkdtemp()
        self.addCleanup(lambda: shutil.rmtree(tmp_dir, ignore_errors=True))
        inbox = Path(tmp_dir) / "01_Inbox"
        know = Path(tmp_dir) / "02_Knowledge"
        inbox.mkdir()
        sample = inbox / "paper_alpha.txt"
        sample.write_text("# Abstract\n\nContent about retrieval.", encoding="utf-8")

        captured = []

        class _FakeRag:
            def ingest_document_dual_write(self, chunks):
                captured.extend(chunks)
                return {"chunks_stored": len(chunks), "neo4j_nodes": 1}

        watcher = InboxWatcher(str(inbox), str(know), hybrid_rag=_FakeRag())

        async def _run():
            with patch("src.utils.parser.parse_document", return_value=[{"text": "Hello", "source": str(sample), "page": 1}]):
                await watcher._handle_new_file(str(sample))

        asyncio.run(_run())
        self.assertEqual(len(captured), 1)
        doc_path = captured[0]["metadata"]["doc_path"]
        self.assertTrue(os.path.exists(doc_path))
        self.assertIn("02_Knowledge", doc_path)
        self.assertEqual(captured[0]["source"], doc_path)


if __name__ == "__main__":
    unittest.main()
