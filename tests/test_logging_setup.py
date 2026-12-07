import logging
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Generator

from src.core.interfaces import ILLMClient
from src.core.orchestrator import ReActOrchestrator
from src.core.orchestrator_config import FAST_TRACK_CONFIG
from src.infrastructure.llm.failover_client import FailoverLLMClient
from src.infrastructure.llm.openrouter_client import OpenRouterLLMClient
from src.shared import logging_setup


class _DummyLLM(ILLMClient):
    def __init__(self, model: str, chunks: list[str], barrier: threading.Barrier | None = None) -> None:
        self.model = model
        self._chunks = chunks
        self._barrier = barrier

    def generate(self, system_prompt: str, user_prompt: str, **kwargs) -> Generator[str, None, None]:
        if self._barrier is not None:
            self._barrier.wait(timeout=3.0)
        for ch in self._chunks:
            yield ch

    def close(self) -> None:
        pass


class _SlowLogRag:
    def __init__(self, barrier: threading.Barrier) -> None:
        self._barrier = barrier
        self._log = logging.getLogger("TestFastRag")

    def retrieve_context(self, query: str, top_k: int = 3, query_vector=None):
        self._barrier.wait(timeout=3.0)
        self._log.info("rag_worker_ran_for=%s", query)
        return [{"text": f"ctx for {query}", "source": "doc.pdf", "page": 1}]


class TestLoggingSetup(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="ds_log_test_"))
        root = logging.getLogger()
        self._orig_handlers = list(root.handlers)
        self._orig_level = root.level
        self._orig_sys_hook = sys.excepthook
        self._orig_thread_hook = threading.excepthook

    def tearDown(self) -> None:
        root = logging.getLogger()
        for h in list(root.handlers):
            if getattr(h, logging_setup._MANAGED_ATTR, False):
                root.removeHandler(h)
                h.close()
        root.handlers = self._orig_handlers
        root.setLevel(self._orig_level)
        sys.excepthook = self._orig_sys_hook
        threading.excepthook = self._orig_thread_hook
        logging_setup.close_native_crash_log()
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_redact_secrets_in_message_and_traceback(self) -> None:
        logging_setup.setup_logging(log_dir=self.tmp_dir, enable_crash_log=False)
        test_logger = logging.getLogger("TestRedact")
        or_secret = "sk-or-v1-" + "abcd1234efgh5678ijkl9012"
        gm_secret = "AIzaSyD-" + "1234567890abcdefghijklmno"
        aq_secret = "AQ.Ab8RN6JBRYG-" + "BjqQaL86NmRIczUfYsWPrCVj"
        neo_uri = "neo4j+s://neo4j:SuperSecretPass@demo.databases.neo4j.io"
        url_tok = "wss://speech.example/v1?TrustedClientToken=SecretTokenXYZ&Sec-MS-GEC=AnotherSecret"

        test_logger.warning("keys: %s %s %s", or_secret, gm_secret, aq_secret)
        try:
            raise RuntimeError(f"auth Bearer SecretBearerToken123456 on {neo_uri} and {url_tok}")
        except RuntimeError:
            test_logger.error("boom", exc_info=True)

        content = (self.tmp_dir / "agent_errors.log").read_text(encoding="utf-8")
        self.assertNotIn(or_secret, content)
        self.assertNotIn(gm_secret, content)
        self.assertNotIn(aq_secret, content)
        self.assertNotIn("SuperSecretPass", content)
        self.assertNotIn("SecretBearerToken123456", content)
        self.assertNotIn("SecretTokenXYZ", content)
        self.assertNotIn("AnotherSecret", content)
        self.assertIn("[REDACTED_KEY]", content)
        self.assertIn("[REDACTED]", content)

    def test_redact_extended_and_preserves_research_ids(self) -> None:
        logging_setup.setup_logging(log_dir=self.tmp_dir, enable_crash_log=False)
        log = logging.getLogger("TestRedactExt")
        safe_ev = "ev_8f9a12bc34de"
        safe_uuid = "550e8400-e29b-41d4-a716-446655440000"
        safe_url = "https://arxiv.org/abs/2401.12345"

        log.warning(
            "url_enc=https://x.test/hook?token%%3Dabc%%2B123%%3Dxyz uri=https://user:s3cr3tPass@api.example.com/v1 "
            'json={"api_key": "my_secret_key_99999"} hdr="Authorization: Bearer tok_abc1234567890xyz" '
            "ev=%s uuid=%s paper=%s",
            safe_ev,
            safe_uuid,
            safe_url,
        )
        try:
            raise ValueError("failed GET https://svc.test/api?api_key=SecretQueryKey999")
        except ValueError:
            log.error("req failed", exc_info=True)

        err_text = (self.tmp_dir / "agent_errors.log").read_text(encoding="utf-8")
        self.assertNotIn("abc%2B123%3Dxyz", err_text)
        self.assertIn("token%3D[REDACTED]", err_text)
        self.assertNotIn("s3cr3tPass", err_text)
        self.assertNotIn("my_secret_key_99999", err_text)
        self.assertNotIn("tok_abc1234567890xyz", err_text)
        self.assertNotIn("SecretQueryKey999", err_text)
        self.assertIn(safe_ev, err_text)
        self.assertIn(safe_uuid, err_text)
        self.assertIn(safe_url, err_text)

    def test_setup_logging_creates_rotating_logs_with_location_and_trace(self) -> None:
        agent_log = logging_setup.setup_logging(log_dir=self.tmp_dir, enable_crash_log=False)
        error_log = self.tmp_dir / "agent_errors.log"
        log = logging.getLogger("TestLocation")

        with logging_setup.trace_scope("trc_test01"):
            log.info("thong_tin_info_chi_vao_agent_log")
            log.warning("canh_bao_test")
            try:
                _ = 1 / 0
            except ZeroDivisionError:
                log.error("chia_cho_khong", exc_info=True)

        agent_text = agent_log.read_text(encoding="utf-8")
        err_text = error_log.read_text(encoding="utf-8")

        self.assertIn("DIGITAL SCHOLAR SESSION START", agent_text)
        self.assertIn("thong_tin_info_chi_vao_agent_log", agent_text)
        self.assertIn("[trace=trc_test01]", agent_text)
        self.assertIn("test_logging_setup.py:", agent_text)

        self.assertNotIn("thong_tin_info_chi_vao_agent_log", err_text)
        self.assertIn("canh_bao_test", err_text)
        self.assertIn("chia_cho_khong", err_text)
        self.assertIn("ZeroDivisionError", err_text)
        self.assertIn("[trace=trc_test01]", err_text)

    def test_setup_logging_idempotent_no_duplicate_handlers(self) -> None:
        for _ in range(3):
            agent_log = logging_setup.setup_logging(log_dir=self.tmp_dir, enable_crash_log=False)
        managed = [h for h in logging.getLogger().handlers if getattr(h, logging_setup._MANAGED_ATTR, False)]
        self.assertEqual(len(managed), 3)
        logging.getLogger("TestIdem").info("UNIQUE_IDEMPOTENT_MARKER_991")
        text = agent_log.read_text(encoding="utf-8")
        self.assertEqual(text.count("UNIQUE_IDEMPOTENT_MARKER_991"), 1)

    def test_threading_excepthook_logs_uncaught_thread_error(self) -> None:
        logging_setup.setup_logging(log_dir=self.tmp_dir, enable_crash_log=False)
        logging_setup.install_exception_hooks()

        def _worker() -> None:
            raise RuntimeError("boom_thread")

        t = threading.Thread(target=_worker, name="CrashTestThread")
        t.start()
        t.join(timeout=3.0)

        err_text = (self.tmp_dir / "agent_errors.log").read_text(encoding="utf-8")
        self.assertIn("Uncaught exception in thread 'CrashTestThread'", err_text)
        self.assertIn("boom_thread", err_text)
        self.assertIn("RuntimeError", err_text)

    def test_concurrent_fast_track_trace_id_isolation(self) -> None:
        agent_log = logging_setup.setup_logging(log_dir=self.tmp_dir, enable_crash_log=False)
        barrier = threading.Barrier(2)
        web_log = logging.getLogger("TestFastWeb")

        def _web(q: str) -> str:
            web_log.info("web_worker_ran_for=%s", q)
            return f"web {q}"

        orch = ReActOrchestrator(
            hybrid_rag=_SlowLogRag(barrier),
            worker=_DummyLLM("m", ["ok"]),
            fast_worker=_DummyLLM("m", ["ok"]),
        )
        errors: list[Exception] = []

        def _run_req(tid: str, q: str) -> None:
            try:
                with logging_setup.trace_scope(tid):
                    list(orch._run_fast_track(q, FAST_TRACK_CONFIG, force_web=True, web_fetcher=_web))
            except Exception as exc:
                errors.append(exc)

        t1 = threading.Thread(target=_run_req, args=("trc_A", "queryA"))
        t2 = threading.Thread(target=_run_req, args=("trc_B", "queryB"))
        t1.start()
        t2.start()
        t1.join(timeout=5.0)
        t2.join(timeout=5.0)
        self.assertEqual(errors, [])

        lines = agent_log.read_text(encoding="utf-8").splitlines()
        rag_a = [ln for ln in lines if "rag_worker_ran_for=queryA" in ln]
        web_a = [ln for ln in lines if "web_worker_ran_for=queryA" in ln]
        rag_b = [ln for ln in lines if "rag_worker_ran_for=queryB" in ln]
        web_b = [ln for ln in lines if "web_worker_ran_for=queryB" in ln]
        self.assertTrue(rag_a and web_a and rag_b and web_b)
        self.assertIn("[trace=trc_A]", rag_a[0])
        self.assertIn("[trace=trc_A]", web_a[0])
        self.assertIn("[trace=trc_B]", rag_b[0])
        self.assertIn("[trace=trc_B]", web_b[0])

    def test_concurrent_failover_telemetry_per_trace(self) -> None:
        logging_setup.setup_logging(log_dir=self.tmp_dir, enable_crash_log=False)
        barrier = threading.Barrier(2)

        class _BranchingPrimary(ILLMClient):
            model = "primary/pro"

            def generate(self, system_prompt: str, user_prompt: str, **kwargs):
                barrier.wait(timeout=3.0)
                if "FAIL_ME" in user_prompt:
                    yield "Hệ thống lõi gặp sự cố kết nối API: Error code: 404"
                else:
                    yield "primary_ok_output"

            def close(self) -> None:
                pass

        client = FailoverLLMClient(primary=_BranchingPrimary(), secondary=_DummyLLM("gemini-2.5-flash", ["sec_ok"]))
        out_map: dict[str, str] = {}

        def _invoke(tid: str, prompt: str) -> None:
            with logging_setup.trace_scope(tid):
                out_map[tid] = "".join(client.generate("sys", prompt))

        t1 = threading.Thread(target=_invoke, args=("trc_ok", "GOOD"))
        t2 = threading.Thread(target=_invoke, args=("trc_fb", "FAIL_ME"))
        t1.start()
        t2.start()
        t1.join(timeout=5.0)
        t2.join(timeout=5.0)

        t_ok = client.get_telemetry("trc_ok")
        t_fb = client.get_telemetry("trc_fb")
        self.assertEqual(len(t_ok), 1)
        self.assertFalse(t_ok[0]["degraded"])
        self.assertEqual(t_ok[0]["actual_model"], "primary/pro")

        self.assertEqual(len(t_fb), 1)
        self.assertTrue(t_fb[0]["degraded"])
        self.assertEqual(t_fb[0]["actual_model"], "gemini-2.5-flash")

        # Multi-call history preserved under same trace_id + both_failed path
        with logging_setup.trace_scope("trc_multi"):
            list(client.generate("sys", "GOOD"))
            list(client.generate("sys", "FAIL_ME"))
            self.assertEqual(len(client.get_telemetry("trc_multi")), 2)
            client_bad = FailoverLLMClient(primary=_DummyLLM("p", []), secondary=_DummyLLM("s", []))

            def _raise(*_a, **_kw):
                raise RuntimeError("secondary_down")

            client_bad.secondary.generate = _raise  # type: ignore[method-assign]
            _ = "".join(client_bad.generate("sys", "x"))
            self.assertEqual(client_bad.get_telemetry("trc_multi")[0]["actual_model"], "FAILED")

    def test_openrouter_empty_content_logs_factual_metadata(self) -> None:
        logging_setup.setup_logging(log_dir=self.tmp_dir, enable_crash_log=False)
        or_client = OpenRouterLLMClient(model="test/reasoning-model")
        fake_chunks = [
            SimpleNamespace(
                usage=None,
                choices=[
                    SimpleNamespace(
                        finish_reason="length",
                        delta=SimpleNamespace(content=None, reasoning="Thinking step 1..."),
                    )
                ],
            ),
            SimpleNamespace(
                usage=SimpleNamespace(
                    prompt_tokens=100,
                    completion_tokens=50,
                    total_tokens=150,
                    completion_tokens_details=SimpleNamespace(reasoning_tokens=50),
                ),
                choices=[],
            ),
        ]
        or_client._client = SimpleNamespace(  # type: ignore[assignment]
            chat=SimpleNamespace(completions=SimpleNamespace(create=lambda **_kw: iter(fake_chunks)))
        )

        out = "".join(or_client.generate("sys", "usr"))
        self.assertEqual(out, "")
        err_text = (self.tmp_dir / "agent_errors.log").read_text(encoding="utf-8")
        self.assertIn("finish_reason=length", err_text)
        self.assertIn("has_reasoning=True", err_text)
        self.assertIn("prompt=100,completion=50,total=150", err_text)
        self.assertIn("reasoning_tokens=50", err_text)


if __name__ == "__main__":
    unittest.main()
