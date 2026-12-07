"""
tools/latency_probe.py — Realistic On-Disk Pipeline Latency Probe (Digital Scholar V7.0-RC).
Tách bạch:
  - Parser On-Disk (file_io, document_parse, normalization, chunking, total_ingestion_local) trên PDF thật.
  - SQLite On-Disk WAL (read_recent_notes, write_quick_note, update_trait, delete_trait, sync_profile).
  - Local Qdrant Vector Search + NoOp Rerank trên đĩa tạm (0 lẫn network latency).
  - Neo4j Cloud / Gemini / Voyage API: giữ trạng thái NOT_VERIFIED_OFFLINE trừ khi truyền `--live`.
"""
import argparse
import gc
import hashlib
import json
import os
import platform
import shutil
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

import fitz

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.core.contracts.memory import CognitiveTrait  # noqa: E402
from src.core.intent_sniffer import HybridIntentSniffer  # noqa: E402
from src.db.memory_store import SQLiteMemoryStore  # noqa: E402
from src.db.qdrant_manager import QdrantManager  # noqa: E402
from src.db.reranker import NoOpReranker  # noqa: E402
from src.services.profile_sync import ProfileSyncService  # noqa: E402
from src.shared.metrics import summarize_percentiles  # noqa: E402
from src.utils.format_cascade import sort_pdf_blocks_column_aware  # noqa: E402
from src.utils.parser import chunk_by_paragraph  # noqa: E402
from src.utils.text_normalize import normalize_for_matching  # noqa: E402

SAMPLE_QUERIES = [
    "mở youtube bài lofi chill",
    "mấy giờ rồi",
    "hôm nay là ngày bao nhiêu",
    "tăng âm lượng lên",
    "ghi chú hôm nay thử nghiệm mô hình mới",
    "Direct Preference Optimization khác gì PPO?",
    "tìm các giả định ẩn trong phần Methodology",
    "so sánh kết quả bài báo trên tập GSM8K",
    "xuất báo cáo tổng hợp ra word",
    "lưu vào hồ sơ rằng tôi thích phân tích cơ chế",
]


class _LocalBenchEmbedder:
    model_name = "bench-det-64"
    dimension = 64

    def warmup(self) -> None:
        pass

    @staticmethod
    def _v(txt: str) -> List[float]:
        h = hashlib.sha256(txt.encode("utf-8")).digest()
        return ([((b - 128) / 128.0) for b in h] * 2)[:64]

    def embed_query(self, text: str) -> List[float]:
        return self._v(text)

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        return [self._v(t) for t in texts]


def _stats(samples: List[float]) -> Dict[str, float]:
    base = summarize_percentiles(samples)
    if not samples:
        return {**base, "min": 0.0, "max": 0.0}
    return {**base, "min": round(min(samples), 3), "max": round(max(samples), 3)}


def probe_intent_sniffer() -> Dict[str, float]:
    sniffer = HybridIntentSniffer()
    for q in SAMPLE_QUERIES[:3]:
        sniffer.sniff(q)  # warm-up
    samples: List[float] = []
    for _ in range(5):
        for q in SAMPLE_QUERIES:
            t0 = time.perf_counter()
            sniffer.sniff(q)
            samples.append((time.perf_counter() - t0) * 1000.0)
    return _stats(samples)


def _create_sample_pdf(path: Path, pages: int) -> None:
    doc = fitz.open()
    for p in range(pages):
        page = doc.new_page()
        page.insert_text((36, 50), f"Section {p + 1}: Experimental Analysis", fontsize=15)
        page.insert_text(
            (36, 80),
            ("Direct Preference Optimization achieves stable convergence across multilingual retrieval benchmarks. " * 6),
            fontsize=10,
        )
    doc.save(str(path))
    doc.close()


def probe_parser_on_disk(tmp_dir: Path) -> Dict[str, Dict[str, float]]:
    small_pdf = tmp_dir / "small_2p.pdf"
    medium_pdf = tmp_dir / "medium_10p.pdf"
    _create_sample_pdf(small_pdf, 2)
    _create_sample_pdf(medium_pdf, 10)
    real_pdf = ROOT_DIR / "Obsidian_Vault" / "02_Knowledge" / "2309.15217v2.pdf"

    targets = [("small_2p_pdf", small_pdf), ("medium_10p_pdf", medium_pdf)]
    if real_pdf.exists():
        targets.append(("real_vault_pdf", real_pdf))

    out: Dict[str, Dict[str, float]] = {}
    for label, fpath in targets:
        io_ms: List[float] = []
        parse_ms: List[float] = []
        norm_ms: List[float] = []
        chunk_ms: List[float] = []
        total_ms: List[float] = []
        # Warm-up
        doc_w = fitz.open(str(fpath))
        _ = [sort_pdf_blocks_column_aware(pg) for pg in doc_w]
        doc_w.close()
        runs = 10
        for _ in range(runs):
            t_start = time.perf_counter()
            raw_bytes = fpath.read_bytes()
            t1 = time.perf_counter()
            doc = fitz.open(stream=raw_bytes, filetype="pdf")
            page_blocks = [sort_pdf_blocks_column_aware(pg) for pg in doc]
            doc.close()
            t2 = time.perf_counter()
            norm_pages = [
                normalize_for_matching(" ".join(b.get("text", "") for b in blks))
                for blks in page_blocks
            ]
            t3 = time.perf_counter()
            for idx, txt in enumerate(norm_pages):
                if txt:
                    chunk_by_paragraph(txt, source=str(fpath), page=idx + 1)
            t4 = time.perf_counter()
            io_ms.append((t1 - t_start) * 1000.0)
            parse_ms.append((t2 - t1) * 1000.0)
            norm_ms.append((t3 - t2) * 1000.0)
            chunk_ms.append((t4 - t3) * 1000.0)
            total_ms.append((t4 - t_start) * 1000.0)
        out[label] = {
            "file_size_kb": round(fpath.stat().st_size / 1024.0, 2),
            "file_io_p50": _stats(io_ms)["p50"],
            "document_parse_p50": _stats(parse_ms)["p50"],
            "normalization_p50": _stats(norm_ms)["p50"],
            "chunking_p50": _stats(chunk_ms)["p50"],
            "total_ingestion_local_p50": _stats(total_ms)["p50"],
            "total_ingestion_local_p95": _stats(total_ms)["p95"],
        }
    return out


def probe_sqlite_on_disk(tmp_dir: Path) -> Dict[str, Dict[str, float]]:
    store = SQLiteMemoryStore(db_path=str(tmp_dir / "bench_wal.db"))
    prof_path = tmp_dir / "User_Profile.md"
    ps = ProfileSyncService(store, str(prof_path))
    try:
        for i in range(10):
            store.save_quick_note(f"Seed note {i}")
            store.upsert_trait(CognitiveTrait(f"mem_b{i}", "thinking_style", f"Seed trait {i}", "manual"))
        ps.sync()

        read_s: List[float] = []
        write_s: List[float] = []
        upd_s: List[float] = []
        del_s: List[float] = []
        sync_s: List[float] = []

        for i in range(30):
            t0 = time.perf_counter()
            store.get_recent_notes(n=10)
            read_s.append((time.perf_counter() - t0) * 1000.0)

            t0 = time.perf_counter()
            store.save_quick_note(f"Probe write {i}")
            write_s.append((time.perf_counter() - t0) * 1000.0)

            t0 = time.perf_counter()
            store.upsert_trait(CognitiveTrait("mem_b0", "thinking_style", f"Updated {i}", "manual", synced_to_md=True))
            upd_s.append((time.perf_counter() - t0) * 1000.0)

            t0 = time.perf_counter()
            store.mark_tombstone(f"mem_b{i % 9 + 1}")
            del_s.append((time.perf_counter() - t0) * 1000.0)

            if i < 15:
                t0 = time.perf_counter()
                ps.sync()
                sync_s.append((time.perf_counter() - t0) * 1000.0)

        return {
            "read_recent_notes": _stats(read_s),
            "write_quick_note": _stats(write_s),
            "update_trait": _stats(upd_s),
            "delete_trait": _stats(del_s),
            "sync_profile": _stats(sync_s),
        }
    finally:
        store.close()


def probe_local_qdrant_rag(tmp_dir: Path) -> Dict[str, Any]:
    qpath = str(tmp_dir / "qdrant_bench")
    qdrant = QdrantManager(storage_path=qpath, embedding=_LocalBenchEmbedder())
    reranker = NoOpReranker()
    try:
        chunks = [
            {
                "text": f"Benchmark paper {i}: Hybrid RAG combines Qdrant dense vector retrieval with Neo4j structural context.",
                "source": f"paper_{i}.pdf",
                "page": 1,
                "metadata": {"paper_id": f"p_{i}", "section_role": "methodology", "chunk_type": "legacy"},
            }
            for i in range(40)
        ]
        qdrant.upsert_chunks(chunks)
        _ = qdrant.search("Hybrid RAG vector retrieval", top_k=5)  # warm-up
        q_ms: List[float] = []
        r_ms: List[float] = []
        e2e_ms: List[float] = []
        for _ in range(30):
            t0 = time.perf_counter()
            hits = qdrant.search("Hybrid RAG vector retrieval", top_k=5)
            t1 = time.perf_counter()
            _ = reranker.rerank("Hybrid RAG vector retrieval", hits, top_k=5)
            t2 = time.perf_counter()
            q_ms.append((t1 - t0) * 1000.0)
            r_ms.append((t2 - t1) * 1000.0)
            e2e_ms.append((t2 - t0) * 1000.0)
        return {
            "qdrant_local_search": _stats(q_ms),
            "noop_reranker": _stats(r_ms),
            "local_e2e_retrieval": _stats(e2e_ms),
            "neo4j_cloud_lookup": "NOT_VERIFIED_OFFLINE",
            "cloud_reranker_api": "NOT_VERIFIED_OFFLINE",
        }
    finally:
        qdrant.close()
        gc.collect()


def run_probe(out_path: Path) -> Dict[str, Any]:
    tmp_dir = Path(tempfile.mkdtemp(prefix="ds_latency_"))
    try:
        payload: Dict[str, Any] = {
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "environment": {
                "os": platform.platform(),
                "python": platform.python_version(),
                "cpu_count": os.cpu_count(),
                "mode": "offline_on_disk_local",
            },
            "intent_sniffer_ms": probe_intent_sniffer(),
            "parser_on_disk_ms": probe_parser_on_disk(tmp_dir),
            "sqlite_wal_on_disk_ms": probe_sqlite_on_disk(tmp_dir),
            "rag_local_ms": probe_local_qdrant_rag(tmp_dir),
        }
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return payload
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Digital Scholar Realistic On-Disk Latency Probe")
    parser.add_argument("--out", default=str(ROOT_DIR / "eval" / "latency_v7_rc.json"))
    args = parser.parse_args()
    res = run_probe(Path(args.out))
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
