"""
memory_store.py — SQLite Persistence Layer cho Trí nhớ, Hồ sơ Tư duy, Side-Effect Ledger & Concept Cache.
"""
import gc
import json
import logging
import os
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from src.core.contracts.agent import PendingGraphSyncRecord, SideEffectRecord
from src.core.contracts.memory import CognitiveTrait
from src.core.interfaces import IMemoryStore
from src.shared.config import LOCALAPPDATA_DIR

logger = logging.getLogger("SQLiteMemoryStore")

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS daily_summaries (
    date       TEXT PRIMARY KEY,
    content    TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS quick_notes (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    content    TEXT    NOT NULL,
    created_at TEXT    NOT NULL
);
CREATE TABLE IF NOT EXISTS memories (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    type       TEXT    NOT NULL DEFAULT 'fact',
    content    TEXT    NOT NULL,
    embedding  TEXT,
    created_at TEXT    NOT NULL
);
CREATE TABLE IF NOT EXISTS retrieval_log (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    query           TEXT    NOT NULL,
    embedding_model TEXT,
    reranker        TEXT,
    policy          TEXT,
    collection      TEXT,
    chunks_json     TEXT,
    latency_ms      REAL,
    created_at      TEXT    NOT NULL
);
CREATE TABLE IF NOT EXISTS cognitive_traits (
    memory_id         TEXT PRIMARY KEY,
    block             TEXT NOT NULL,
    statement         TEXT NOT NULL,
    source            TEXT NOT NULL,
    version           INTEGER NOT NULL DEFAULT 1,
    distinct_days_json TEXT NOT NULL DEFAULT '[]',
    status             TEXT NOT NULL DEFAULT 'active',
    expires_at         TEXT,
    updated_at         TEXT NOT NULL,
    synced_to_md       INTEGER NOT NULL DEFAULT 0,
    topic_contexts_json TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS pending_graph_sync (
    id          TEXT PRIMARY KEY,
    operation   TEXT NOT NULL,
    paper_id    TEXT NOT NULL,
    payload     TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'PENDING',
    retry_count INTEGER NOT NULL DEFAULT 0,
    last_error  TEXT,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS side_effect_ledger (
    dedup_key    TEXT PRIMARY KEY,
    tool_name    TEXT NOT NULL,
    status       TEXT NOT NULL,
    external_id  TEXT,
    payload_json TEXT NOT NULL DEFAULT '{}',
    updated_at   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS concept_embeddings (
    concept_id      TEXT PRIMARY KEY,
    role            TEXT NOT NULL,
    preferred_en    TEXT NOT NULL,
    alt_labels_json TEXT NOT NULL DEFAULT '[]',
    status          TEXT NOT NULL DEFAULT 'emergent',
    vector_json     TEXT NOT NULL DEFAULT '[]',
    model           TEXT NOT NULL DEFAULT '',
    updated_at      TEXT NOT NULL
);
"""


def _get_default_db_path() -> Path:
    if os.name == "nt" and LOCALAPPDATA_DIR:
        app_dir = Path(LOCALAPPDATA_DIR) / "DigitalScholar"
        app_dir.mkdir(parents=True, exist_ok=True)
        return app_dir / "memory.db"
    return Path(__file__).resolve().parent.parent.parent / "memory.db"


class SQLiteMemoryStore(IMemoryStore):
    """Triển khai IMemoryStore bằng SQLite (thread-safe, WAL mode)."""

    def __init__(self, db_path: Optional[str] = None) -> None:
        self._db_path = Path(db_path) if db_path else _get_default_db_path()
        self._conn: Optional[sqlite3.Connection] = None
        self._lock = threading.RLock()
        self._in_tx: bool = False
        self._connect()

    def _connect(self) -> None:
        is_mem = str(self._db_path) == ":memory:"
        if not is_mem:
            self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self._db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL;")
        self._conn.execute("PRAGMA foreign_keys=ON;")
        self.migrate_schema()

    def migrate_schema(self) -> None:
        """Tạo mới hoặc nâng cấp schema theo cách idempotent (an toàn chạy nhiều lần)."""
        with self._lock:
            self._conn.cursor().executescript(_SCHEMA_SQL)
            for col_sql in (
                "ALTER TABLE cognitive_traits ADD COLUMN synced_to_md INTEGER NOT NULL DEFAULT 0",
                "ALTER TABLE cognitive_traits ADD COLUMN topic_contexts_json TEXT NOT NULL DEFAULT '[]'",
            ):
                try:
                    self._conn.execute(col_sql)
                except sqlite3.OperationalError as exc:
                    logger.debug("[MemoryStore] Column migration skipped: %s", exc)
            self._conn.commit()

    def _now_iso(self) -> str:
        return datetime.now().strftime("%Y-%m-%dT%H:%M:%S")

    def save_daily_summary(self, date_str: str, content: str) -> None:
        sql = "INSERT OR REPLACE INTO daily_summaries (date, content, updated_at) VALUES (?, ?, ?)"
        with self._lock:
            self._conn.execute(sql, (date_str, content, self._now_iso()))
            self._conn.commit()

    def save_quick_note(self, content: str) -> None:
        sql = "INSERT INTO quick_notes (content, created_at) VALUES (?, ?)"
        with self._lock:
            self._conn.execute(sql, (content, self._now_iso()))
            self._conn.commit()

    def save_memory(self, memory_type: str, content: str) -> None:
        sql = "INSERT INTO memories (type, content, embedding, created_at) VALUES (?, ?, NULL, ?)"
        with self._lock:
            self._conn.execute(sql, (memory_type, content, self._now_iso()))
            self._conn.commit()

    def get_recent_summaries(self, n: int = 7) -> List[Dict[str, Any]]:
        sql = "SELECT date, content, updated_at FROM daily_summaries ORDER BY date DESC LIMIT ?"
        with self._lock:
            rows = self._conn.execute(sql, (n,)).fetchall()
        return [dict(r) for r in rows]

    def get_recent_notes(self, n: int = 20) -> List[Dict[str, Any]]:
        sql = "SELECT id, content, created_at FROM quick_notes ORDER BY id DESC LIMIT ?"
        with self._lock:
            rows = self._conn.execute(sql, (n,)).fetchall()
        return [dict(r) for r in rows]

    def get_memories_by_type(self, memory_type: str, n: int = 20) -> List[Dict[str, Any]]:
        sql = "SELECT id, type, content, created_at FROM memories WHERE type = ? ORDER BY id DESC LIMIT ?"
        with self._lock:
            rows = self._conn.execute(sql, (memory_type, n)).fetchall()
        return [dict(r) for r in rows]

    def log_retrieval(
        self, query: str, config_meta: Dict[str, Any], chunks: List[Dict[str, Any]], latency_ms: float
    ) -> None:
        clean_chunks = [
            {
                "chunk_id": c.get("chunk_id"),
                "score": c.get("score"),
                "rerank_score": c.get("rerank_score"),
                "source": c.get("source"),
                "rank_before": c.get("rank_before"),
                "rank_after": c.get("rank_after"),
                "text_preview": (c.get("text", "")[:100] + "...") if c.get("text") else "",
            }
            for c in chunks
        ]
        sql = (
            "INSERT INTO retrieval_log (query, embedding_model, reranker, policy, collection, "
            "chunks_json, latency_ms, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
        )
        with self._lock:
            self._conn.execute(
                sql,
                (
                    query,
                    config_meta.get("embedding_model", ""),
                    config_meta.get("reranker", ""),
                    config_meta.get("policy", ""),
                    json.dumps(config_meta, ensure_ascii=False),
                    json.dumps(clean_chunks, ensure_ascii=False),
                    latency_ms,
                    self._now_iso(),
                ),
            )
            self._conn.commit()

    # ── Cognitive Profile CRUD ────────────────────────────────────────────────

    @staticmethod
    def _row_to_trait(row: sqlite3.Row) -> CognitiveTrait:
        keys = row.keys()
        synced_raw = row["synced_to_md"] if "synced_to_md" in keys else 0
        ctx_raw = row["topic_contexts_json"] if "topic_contexts_json" in keys else "[]"
        return CognitiveTrait(
            memory_id=row["memory_id"],
            block=row["block"],
            statement=row["statement"],
            source=row["source"],
            version=int(row["version"]),
            distinct_session_ids=json.loads(row["distinct_days_json"] or "[]"),
            status=row["status"],
            expires_at=row["expires_at"],
            updated_at=row["updated_at"],
            synced_to_md=bool(synced_raw),
            topic_contexts=json.loads(ctx_raw or "[]"),
        )

    def get_trait(self, memory_id: str) -> Optional[CognitiveTrait]:
        """Lấy một CognitiveTrait theo memory_id."""
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM cognitive_traits WHERE memory_id = ?", (memory_id,)
            ).fetchone()
        return self._row_to_trait(row) if row else None

    def get_traits(
        self, status: Optional[str] = None, block: Optional[str] = None
    ) -> List[CognitiveTrait]:
        """Lấy danh sách CognitiveTrait theo trạng thái / khối."""
        clauses: List[str] = []
        params: List[Any] = []
        if status:
            clauses.append("status = ?")
            params.append(status)
        if block:
            clauses.append("block = ?")
            params.append(block)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM cognitive_traits {where} ORDER BY memory_id ASC", params
            ).fetchall()
        return [self._row_to_trait(r) for r in rows]

    def _write_trait_row(self, trait: CognitiveTrait, existing: Optional[CognitiveTrait], now: str) -> None:
        changed = existing is not None and (
            existing.statement != trait.statement
            or existing.status != trait.status
            or existing.block != trait.block
            or existing.source != trait.source
        )
        next_ver = (existing.version + 1) if changed else trait.version
        sql = (
            "INSERT OR REPLACE INTO cognitive_traits "
            "(memory_id, block, statement, source, version, distinct_days_json, status, expires_at, updated_at, synced_to_md, topic_contexts_json) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
        )
        self._conn.execute(
            sql,
            (
                trait.memory_id, trait.block, trait.statement, trait.source, next_ver,
                json.dumps(sorted(set(trait.distinct_session_ids)), ensure_ascii=False),
                trait.status, trait.expires_at, now, 1 if trait.synced_to_md else 0,
                json.dumps(list(dict.fromkeys(trait.topic_contexts)), ensure_ascii=False),
            ),
        )

    def upsert_trait(self, trait: CognitiveTrait) -> CognitiveTrait:
        """Thêm mới hoặc cập nhật (tăng version) cho CognitiveTrait."""
        now = self._now_iso()
        with self._lock:
            row = self._conn.execute("SELECT * FROM cognitive_traits WHERE memory_id = ?", (trait.memory_id,)).fetchone()
            existing = self._row_to_trait(row) if row else None
            self._write_trait_row(trait, existing, now)
            if not self._in_tx:
                self._conn.commit()
        return self.get_trait(trait.memory_id) or trait

    def apply_trait_batch(self, batch_fn: Callable[["SQLiteMemoryStore"], Any]) -> Any:
        """Chạy hàng loạt thao tác trait trong 1 transaction SQLite nguyên tử."""
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            self._in_tx = True
            try:
                res = batch_fn(self)
                self._conn.commit()
                return res
            except Exception:
                self._conn.rollback()
                raise
            finally:
                self._in_tx = False

    def mark_traits_synced_to_md(self, memory_ids: List[str]) -> None:
        """Đánh dấu danh sách trait đã được ghi an toàn ra User_Profile.md."""
        if not memory_ids:
            return
        placeholders = ",".join("?" for _ in memory_ids)
        with self._lock:
            self._conn.execute(
                f"UPDATE cognitive_traits SET synced_to_md = 1 WHERE memory_id IN ({placeholders})",
                list(memory_ids),
            )
            if not self._in_tx:
                self._conn.commit()

    def mark_tombstone(self, memory_id: str) -> bool:
        """Xóa mềm một CognitiveTrait để ngăn auto-consolidator hồi sinh."""
        with self._lock:
            cur = self._conn.execute(
                "UPDATE cognitive_traits SET status = 'tombstone', version = version + 1, updated_at = ? "
                "WHERE memory_id = ?",
                (self._now_iso(), memory_id),
            )
            if not self._in_tx:
                self._conn.commit()
            return cur.rowcount > 0

    def promote_pending_trait(self, memory_id: str, statement: Optional[str] = None) -> bool:
        """Thăng cấp trait từ pending_review lên active/manual."""
        trait = self.get_trait(memory_id)
        if not trait:
            return False
        updated = CognitiveTrait(
            memory_id=trait.memory_id,
            block=trait.block,
            statement=statement if statement is not None else trait.statement,
            source="manual",
            version=trait.version,
            distinct_session_ids=trait.distinct_session_ids,
            status="active",
            expires_at=trait.expires_at,
        )
        self.upsert_trait(updated)
        return True

    # ── Side-Effect Idempotency Ledger ────────────────────────────────────────

    def record_side_effect_pending(
        self, dedup_key: str, tool_name: str, payload: Optional[Dict[str, Any]] = None
    ) -> None:
        """Ghi nhận trạng thái PENDING trước khi gọi thao tác ngoài."""
        sql = (
            "INSERT OR REPLACE INTO side_effect_ledger "
            "(dedup_key, tool_name, status, external_id, payload_json, updated_at) "
            "VALUES (?, ?, 'PENDING', NULL, ?, ?)"
        )
        with self._lock:
            self._conn.execute(sql, (dedup_key, tool_name, json.dumps(payload or {}, ensure_ascii=False), self._now_iso()))
            self._conn.commit()

    def record_side_effect_completed(self, dedup_key: str, external_id: str) -> None:
        """Đánh dấu thao tác đã hoàn tất cùng external_id."""
        with self._lock:
            self._conn.execute(
                "UPDATE side_effect_ledger SET status = 'COMPLETED', external_id = ?, updated_at = ? "
                "WHERE dedup_key = ?",
                (external_id, self._now_iso(), dedup_key),
            )
            self._conn.commit()

    def record_side_effect_status(
        self, dedup_key: str, status: str, external_id: Optional[str] = None
    ) -> None:
        """Cập nhật trạng thái tùy chọn (FAILED | NEEDS_REVIEW | COMPLETED) cho side_effect_ledger."""
        with self._lock:
            self._conn.execute(
                "UPDATE side_effect_ledger SET status = ?, external_id = COALESCE(?, external_id), updated_at = ? "
                "WHERE dedup_key = ?",
                (status, external_id, self._now_iso(), dedup_key),
            )
            self._conn.commit()

    def get_side_effect(self, dedup_key: str) -> Optional[SideEffectRecord]:
        """Truy vấn sổ cái chống lặp theo dedup_key."""
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM side_effect_ledger WHERE dedup_key = ?", (dedup_key,)
            ).fetchone()
        if not row:
            return None
        return SideEffectRecord(
            dedup_key=row["dedup_key"],
            tool_name=row["tool_name"],
            status=row["status"],
            external_id=row["external_id"],
            updated_at=row["updated_at"],
        )

    def enqueue_graph_sync(
        self,
        sync_id: str,
        operation: str,
        paper_id: str,
        payload: Dict[str, Any],
        last_error: str = "",
    ) -> None:
        """Lưu tác vụ đồng bộ bù Neo4j vào SQLite khi Neo4j tạm thời thất bại."""
        now = self._now_iso()
        payload_str = json.dumps(payload, ensure_ascii=False)
        sql = (
            "INSERT INTO pending_graph_sync (id, operation, paper_id, payload, status, retry_count, last_error, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 'PENDING', 0, ?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET operation=excluded.operation, paper_id=excluded.paper_id, "
            "payload=excluded.payload, status='PENDING', last_error=excluded.last_error, updated_at=excluded.updated_at"
        )
        with self._lock:
            self._conn.execute(sql, (sync_id, operation, paper_id, payload_str, last_error[:400], now, now))
            self._conn.commit()

    def list_pending_graph_sync(self, limit: int = 50) -> List[PendingGraphSyncRecord]:
        """Lấy danh sách tác vụ đồng bộ Neo4j đang chờ xử lý."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM pending_graph_sync WHERE status = 'PENDING' ORDER BY created_at ASC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            PendingGraphSyncRecord(
                id=r["id"], operation=r["operation"], paper_id=r["paper_id"], payload=r["payload"],
                status=r["status"], retry_count=int(r["retry_count"]), last_error=r["last_error"] or "",
                created_at=r["created_at"], updated_at=r["updated_at"],
            )
            for r in rows
        ]

    def mark_graph_sync_synced(self, sync_id: str) -> None:
        """Đánh dấu tác vụ pending_graph_sync đã xác minh SYNCED trên Neo4j."""
        with self._lock:
            self._conn.execute(
                "UPDATE pending_graph_sync SET status = 'SYNCED', last_error = '', updated_at = ? WHERE id = ?",
                (self._now_iso(), sync_id),
            )
            self._conn.commit()

    def mark_graph_sync_retry(self, sync_id: str, error: str) -> None:
        """Tăng retry_count và ghi lại lỗi mới nhất cho tác vụ pending_graph_sync."""
        with self._lock:
            self._conn.execute(
                "UPDATE pending_graph_sync SET retry_count = retry_count + 1, last_error = ?, updated_at = ? WHERE id = ?",
                ((error or "")[:400], self._now_iso(), sync_id),
            )
            self._conn.commit()

    # ── Concept Embeddings Cache ──────────────────────────────────────────────

    def save_concept_record(
        self,
        concept_id: str,
        role: str,
        preferred_en: str,
        alt_labels: List[str],
        status: str,
        vector: List[float],
        model: str = "",
    ) -> None:
        """Lưu CanonicalConcept và vector cache để lần khởi động sau không nhúng lại."""
        sql = (
            "INSERT OR REPLACE INTO concept_embeddings "
            "(concept_id, role, preferred_en, alt_labels_json, status, vector_json, model, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
        )
        with self._lock:
            self._conn.execute(
                sql,
                (
                    concept_id,
                    role,
                    preferred_en,
                    json.dumps(list(alt_labels), ensure_ascii=False),
                    status,
                    json.dumps(list(vector)),
                    model,
                    self._now_iso(),
                ),
            )
            self._conn.commit()

    def list_concept_records(self) -> List[Dict[str, Any]]:
        """Nạp toàn bộ CanonicalConcept và vector đã cache từ SQLite."""
        with self._lock:
            rows = self._conn.execute("SELECT * FROM concept_embeddings").fetchall()
        return [
            {
                "concept_id": r["concept_id"],
                "role": r["role"],
                "preferred_en": r["preferred_en"],
                "alt_labels": json.loads(r["alt_labels_json"] or "[]"),
                "status": r["status"],
                "vector": json.loads(r["vector_json"] or "[]"),
                "model": r["model"],
            }
            for r in rows
        ]

    def close(self) -> None:
        """Đóng kết nối SQLite an toàn."""
        with self._lock:
            if self._conn:
                try:
                    self._conn.close()
                    self._conn = None
                except Exception as e:
                    logger.error("[MemoryStore] Lỗi đóng kết nối: %s", e)
        gc.collect()
