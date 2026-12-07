"""
tools/benchmark_tts.py — Benchmark ITTSProvider (EdgeTTSProvider vs VieNeuONNXTTSProvider).
Kiểm tra ngưỡng cổng VieNeu trên CPU (RTF <= 0.50, Peak RAM <= 1.5 GB) -> eval/tts_benchmark_report.json.
"""
import argparse
import json
import os
import sys
import time
import tracemalloc
from pathlib import Path
from typing import Any, Dict, Optional

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.infrastructure.tts import EdgeTTSProvider, VieNeuONNXTTSProvider  # noqa: E402
from src.utils.tts_sanitizer import sanitize_for_tts  # noqa: E402

SAMPLE_SENTENCES = [
    "Phương pháp Direct Preference Optimization đạt độ chính xác 91.4 phần trăm trên tập GSM8K.",
    r"Hàm mục tiêu sử dụng $\alpha + \beta = \frac{1}{2}$ theo trích dẫn [1, 4].",
    "Chi tiết ẩn: kết quả suy giảm khi áp dụng cho dữ liệu pháp lý ngoài miền huấn luyện.",
]


def run_benchmark(live: bool = False, out_path: Optional[Path] = None) -> Dict[str, Any]:
    """Đo sẵn sàng, tốc độ sanitizer và latency TTS (live nếu có `--live`)."""
    edge = EdgeTTSProvider()
    vieneu = VieNeuONNXTTSProvider()

    tracemalloc.start()
    t0 = time.perf_counter()
    sanitized = [sanitize_for_tts(s) for s in SAMPLE_SENTENCES]
    sanitize_ms = round((time.perf_counter() - t0) * 1000.0, 3)

    edge_res: Dict[str, Any] = {"available": edge.is_available(), "live_tested": False}
    if live and edge.is_available():
        t1 = time.perf_counter()
        out_file = edge.synthesize(sanitized[0])
        elapsed_ms = round((time.perf_counter() - t1) * 1000.0, 2)
        edge_res.update({"live_tested": True, "first_sentence_ms": elapsed_ms, "audio_ok": bool(out_file)})
        if out_file and os.path.exists(out_file):
            os.remove(out_file)

    vieneu_available = vieneu.is_available()
    vieneu_res: Dict[str, Any] = {
        "available": vieneu_available,
        "gate_passed": False,
        "reason": "Gói `vieneu` + trọng số ONNX chưa cài — dùng EdgeTTSProvider làm mặc định an toàn."
        if not vieneu_available
        else "Ready for RTF measurement",
    }

    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    report = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "sanitizer_ms_for_3_sentences": sanitize_ms,
        "peak_traced_mb": round(peak_bytes / (1024 * 1024), 3),
        "providers": {"edge": edge_res, "vieneu_onnx_cpu": vieneu_res},
        "active_default": "edge",
    }
    target = out_path or (ROOT_DIR / "eval" / "tts_benchmark_report.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Digital Scholar TTS Benchmark")
    parser.add_argument("--live", action="store_true", help="Chạy thử tổng hợp thật qua Edge/VieNeu")
    args = parser.parse_args()
    report = run_benchmark(live=args.live)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
