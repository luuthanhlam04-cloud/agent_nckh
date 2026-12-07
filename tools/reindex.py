"""
tools/reindex.py — Công cụ Re-index An Toàn (Staging Build -> Verify -> Atomic Swap -> Neo4j Cleanup).
Bắt buộc `--confirm`. Không bao giờ xóa index live trước khi index mới xây xong và kiểm chứng.
"""
import argparse
import gc
import logging
import os
import shutil
import sys
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, List, Optional

from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.db.hybrid_rag import QDRANT_PATH, HybridRAG  # noqa: E402
from src.db.qdrant_manager import QdrantManager  # noqa: E402
from src.utils.parser import parse_with_quality_gate  # noqa: E402

logger = logging.getLogger("Reindex")

KNOWLEDGE_DIR = Path(__file__).resolve().parent.parent / "Obsidian_Vault" / "02_Knowledge"
SUPPORTED_EXTS = {".pdf", ".docx", ".pptx", ".html", ".htm", ".txt", ".md"}


def collect_source_files(knowledge_dir: Path) -> List[Path]:
    """Thu thập tài liệu gốc hợp lệ trực tiếp trong 02_Knowledge (bỏ qua Notes/*.md và file tạm)."""
    files: List[Path] = []
    if not knowledge_dir.exists():
        return files
    for p in sorted(knowledge_dir.iterdir()):
        if not p.is_file() or p.name.startswith(".") or p.name.startswith("~$"):
            continue
        if p.suffix.lower() in SUPPORTED_EXTS:
            files.append(p)
    return files


def backup_qdrant_storage(qdrant_path: str) -> str:
    """Tạo bản sao dự phòng qdrant_storage có gắn timestamp."""
    if not os.path.exists(qdrant_path):
        return ""
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_dir = f"{qdrant_path}_backup_{ts}"
    shutil.copytree(qdrant_path, backup_dir)
    return backup_dir


def _swap_staging_dir(staging_dir: str, live_dir: str, backup_dir: str) -> None:
    """Đổi tên 2 bước trên Windows kèm tự động rollback về backup nếu bước swap thất bại."""
    moved_live = False
    if os.path.exists(live_dir):
        if os.path.exists(backup_dir):
            shutil.rmtree(backup_dir, ignore_errors=True)
        os.rename(live_dir, backup_dir)
        moved_live = True
    try:
        os.rename(staging_dir, live_dir)
    except Exception:
        if moved_live and os.path.exists(backup_dir) and not os.path.exists(live_dir):
            os.rename(backup_dir, live_dir)
        raise


def _verify_staging_store(staging_dir: str, embedding: Any = None) -> int:
    verifier = QdrantManager(storage_path=staging_dir, embedding=embedding)
    try:
        return verifier.count_points()
    finally:
        verifier.close()
        gc.collect()


def run_reindex(
    confirm: bool,
    knowledge_dir: Path = KNOWLEDGE_DIR,
    qdrant_path: str = QDRANT_PATH,
    neo4j_manager: Any = None,
    embedding: Any = None,
    on_batch_ingested: Optional[Callable[[Path, list, Any, HybridRAG], None]] = None,
) -> int:
    """Thực thi re-index vào thư mục staging, kiểm chứng rồi mới swap sang thư mục live."""
    if not confirm:
        print("[ABORT] Lệnh reindex sẽ dựng lại Qdrant và đồng bộ Neo4j.")
        print("Hãy truyền cờ `--confirm` để xác nhận thực hiện.")
        return 2

    load_dotenv()
    files = collect_source_files(knowledge_dir)
    if not files:
        print(f"[INFO] Không tìm thấy tài liệu gốc trong {knowledge_dir}.")
        return 0

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    staging_dir = f"{qdrant_path}_staging_{ts}"
    backup_dir = f"{qdrant_path}_backup_{ts}"
    run_id = f"reindex_{ts}_{uuid.uuid4().hex[:6]}"
    ingested_sources: List[str] = []

    staging_qdrant = QdrantManager(storage_path=staging_dir, embedding=embedding)
    rag = HybridRAG(qdrant=staging_qdrant, neo4j=neo4j_manager)
    total_chunks = 0
    try:
        for fpath in files:
            chunks, report = parse_with_quality_gate(str(fpath))
            for ch in chunks:
                ch["source"] = str(fpath)
                ch.setdefault("metadata", {})["doc_path"] = str(fpath)
            if not chunks or not report.passed_gate:
                print(f"[SKIP] {fpath.name}: gate={'PASS' if report.passed_gate else 'FAIL'} chunks={len(chunks)}")
                continue
            res = rag.ingest_document_dual_write(chunks, reindex_run_id=run_id)
            total_chunks += res.get("chunks_stored", 0)
            ingested_sources.append(str(fpath))
            if on_batch_ingested is not None:
                on_batch_ingested(fpath, chunks, report, rag)
            print(f"[STAGE] {fpath.name}: {res.get('chunks_stored')} Qdrant, {res.get('neo4j_nodes')} Neo4j")
    except Exception as exc:
        logger.error("[Reindex] Lỗi ở staging — index live giữ nguyên: %s", exc)
        rag.close()
        gc.collect()
        shutil.rmtree(staging_dir, ignore_errors=True)
        return 1
    finally:
        rag.close()
        gc.collect()

    if total_chunks <= 0 or _verify_staging_store(staging_dir, embedding=embedding) <= 0:
        shutil.rmtree(staging_dir, ignore_errors=True)
        print("[ABORT] Staging không có chunk hợp lệ — giữ nguyên index live.")
        return 1

    _swap_staging_dir(staging_dir, qdrant_path, backup_dir)
    if neo4j_manager is not None:
        for src in ingested_sources:
            try:
                neo4j_manager.cleanup_stale_paper_chunks(src, run_id)
            except Exception as exc:
                logger.warning("[Reindex] Cleanup orphan chunks skipped (%s): %s", src, exc)

    print(f"[DONE] Re-index Staging Swap hoàn tất: {total_chunks} chunks (Backup: {backup_dir}).")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Digital Scholar Safe Dual-Write Re-indexer")
    parser.add_argument("--confirm", action="store_true", help="Xác nhận dựng staging, xác minh và swap")
    args = parser.parse_args()
    return run_reindex(confirm=args.confirm)


if __name__ == "__main__":
    sys.exit(main())
