"""
qdrant_manager.py — Qdrant Embedded Vector Store Adapter (Layer 3: Infrastructure).
"""
import gc
import hashlib
import logging
import os
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    FilterSelector,
    MatchAny,
    MatchValue,
    PointStruct,
    VectorParams,
)

from src.core.interfaces import IKnowledgeStore
from src.db.embeddings import get_embedding
from src.utils.text_normalize import (
    SCHOLAR_UUID_NAMESPACE,
    deterministic_chunk_uuid,
    normalize_for_matching,
)

logger = logging.getLogger("HybridRAG")

QDRANT_COLLECTION_NAME = "scholar_knowledge"
QDRANT_PATH = os.path.join(os.path.dirname(__file__), "../../qdrant_storage")


class EmbeddingDimensionMismatch(Exception):
    """Raised when stored Qdrant collection dimension differs from current embedding model."""

    def __init__(self, expected: int, actual: int, model: str) -> None:
        super().__init__(
            f"Kích thước vector không khớp! Collection yêu cầu {expected}, "
            f"nhưng model {model} trả về {actual}."
        )
        self.expected = expected
        self.actual = actual
        self.model = model


class QdrantManager(IKnowledgeStore):
    """
    Quản lý Vector Database Qdrant chạy ở chế độ Embedded (Local).
    - Không cần Docker, không cần server riêng.
    - Ghi thẳng file nhị phân xuống SSD NVMe qua đường dẫn QDRANT_PATH.
    """

    def __init__(self, storage_path: Optional[str] = None, embedding: Any = None) -> None:
        self._client: Optional[QdrantClient] = None
        self._storage_path = storage_path
        self.embedding = embedding or get_embedding()

    def _active_path(self) -> str:
        return self._storage_path or QDRANT_PATH

    def _get_client(self) -> QdrantClient:
        """Lazy-init client để tiết kiệm RAM khi không dùng."""
        if self._client is None:
            path = self._active_path()
            os.makedirs(path, exist_ok=True)
            self._client = QdrantClient(path=path)
            logger.info("[Qdrant] Đã kết nối Embedded tại: %s", path)
            self._ensure_collection()
        return self._client

    def ping(self) -> None:
        """Khởi động/Wakeup client và model (dùng cho Benchmark)."""
        self.embedding.warmup()
        if self._client is None:
            self._get_client()
        else:
            self._client.get_collections()

    def _has_dimension_mismatch(self) -> bool:
        try:
            col_info = self._client.get_collection(collection_name=QDRANT_COLLECTION_NAME)
            actual_dim = self.embedding.dimension
            expected_dim = col_info.config.params.vectors.size
            if actual_dim != expected_dim:
                raise EmbeddingDimensionMismatch(
                    expected=expected_dim,
                    actual=actual_dim,
                    model=self.embedding.model_name,
                )
            return False
        except EmbeddingDimensionMismatch as exc:
            logger.error(str(exc))
            return True
        except Exception as exc:
            logger.debug("[Qdrant] Dimension check fallback: %s", exc)
            return False

    def _create_collection(self) -> None:
        self._client.create_collection(
            collection_name=QDRANT_COLLECTION_NAME,
            vectors_config=VectorParams(
                size=self.embedding.dimension,
                distance=Distance.COSINE,
            ),
        )

    def _backup_and_recreate(self) -> None:
        if self._client:
            self._client.close()
            self._client = None
        path = self._active_path()
        if os.path.exists(path):
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            backup_path = f"{path}_backup_{timestamp}"
            os.rename(path, backup_path)
            logger.warning("[Qdrant] Đã backup CSDL cũ ra: %s", backup_path)
        os.makedirs(path, exist_ok=True)
        self._client = QdrantClient(path=path)
        self._create_collection()
        logger.info(
            "[Qdrant] Đã recreate collection: '%s' với size %s",
            QDRANT_COLLECTION_NAME,
            self.embedding.dimension,
        )

    def _ensure_collection(self) -> None:
        """Tạo collection nếu chưa tồn tại hoặc sai dimension."""
        existing = [c.name for c in self._client.get_collections().collections]
        if QDRANT_COLLECTION_NAME not in existing:
            self._create_collection()
            logger.info("[Qdrant] Đã tạo collection: '%s'", QDRANT_COLLECTION_NAME)
        elif self._has_dimension_mismatch():
            logger.warning("[Qdrant] Collection dimension mismatch. Recreating...")
            self._backup_and_recreate()
        else:
            logger.info(
                "[Qdrant] Collection '%s' đã tồn tại và đúng dimension.",
                QDRANT_COLLECTION_NAME,
            )

    def embed_text(self, text: str) -> List[float]:
        """Chuyển đổi đoạn văn bản thành vector số học."""
        return self.embedding.embed_query(text)

    def upsert_chunks(self, chunks: List[Dict[str, Any]]) -> List[str]:
        """Lưu danh sách các chunk văn bản vào Qdrant và trả về chunk_ids."""
        client = self._get_client()
        chunk_ids: List[str] = []
        points: List[PointStruct] = []

        texts_to_embed = [chunk["text"] for chunk in chunks]
        vectors = self.embedding.embed_documents(texts_to_embed)
        occ_counts: Dict[Tuple[str, str, str, str], int] = {}

        for i, chunk in enumerate(chunks):
            metadata = chunk.get("metadata", {})
            chunk_type = metadata.get("chunk_type", "legacy")
            section_role = metadata.get("section_role", "other")
            paper_key = (
                metadata.get("paper_id")
                or os.path.basename(metadata.get("doc_path") or chunk.get("source") or "doc")
            )
            sig = (paper_key, chunk_type, section_role, hashlib.sha1(chunk["text"].encode("utf-8")).hexdigest()[:12])
            occ = occ_counts.get(sig, 0)
            occ_counts[sig] = occ + 1

            raw_cid = metadata.get("chunk_id")
            if raw_cid and len(str(raw_cid)) >= 32:
                chunk_id = str(raw_cid)
            else:
                chunk_id = deterministic_chunk_uuid(paper_key, chunk_type, section_role, chunk["text"], occ)
            parent_id = metadata.get("parent_id")

            payload: Dict[str, Any] = {
                "chunk_type": chunk_type,
                "text": chunk["text"],
                "source": chunk.get("source", "unknown"),
                "page": chunk.get("page", 0),
                "paper_id": metadata.get("paper_id", ""),
                "document_version": metadata.get("document_version", ""),
                "doc_path": metadata.get("doc_path", chunk.get("source", "")),
                "section_title": metadata.get("section_title", ""),
                "section_role": metadata.get("section_role", "other"),
                **metadata,
            }
            if parent_id:
                payload["parent_id"] = parent_id

            points.append(PointStruct(id=chunk_id, vector=vectors[i], payload=payload))
            chunk_ids.append(chunk_id)

        client.upsert(collection_name=QDRANT_COLLECTION_NAME, points=points)
        logger.info("[Qdrant] Đã lưu %d chunks thành công (bao gồm Parent & Child).", len(points))
        return chunk_ids

    def _resolve_parent_results(
        self,
        client: QdrantClient,
        top_candidates: List[Any],
    ) -> List[Dict[str, Any]]:
        """Ánh xạ Child hits sang Parent chunk gốc (giữ nguyên chunk legacy)."""
        final_results: List[Dict[str, Any]] = []
        parent_ids_to_fetch: set[str] = set()
        child_mapping: Dict[str, Dict[str, Any]] = {}

        for r in top_candidates:
            pid = r.payload.get("parent_id")
            score = r.score
            if pid:
                if pid not in child_mapping:
                    parent_ids_to_fetch.add(pid)
                    child_mapping[pid] = {
                        "score": score,
                        "child_text": r.payload.get("text", ""),
                    }
            else:
                final_results.append(
                    {
                        "chunk_id": str(r.id),
                        "score": round(score, 4),
                        "text": r.payload.get("text", ""),
                        "source": r.payload.get("source", ""),
                        "page": r.payload.get("page", 0),
                        "metadata": dict(r.payload),
                    }
                )

        if parent_ids_to_fetch:
            parents = client.retrieve(
                collection_name=QDRANT_COLLECTION_NAME,
                ids=list(parent_ids_to_fetch),
                with_payload=True,
            )
            for p in parents:
                pid = str(p.id)
                child_info = child_mapping.get(pid, {})
                final_results.append(
                    {
                        "chunk_id": pid,
                        "score": round(child_info.get("score", 0.0), 4),
                        "text": p.payload.get("text", ""),
                        "source": p.payload.get("source", ""),
                        "page": p.payload.get("page", 0),
                        "highlight": child_info.get("child_text", ""),
                        "metadata": dict(p.payload),
                    }
                )
        return final_results

    def search(
        self,
        query: str,
        top_k: int = 5,
        filter_source: Optional[str] = None,
        query_vector: Optional[List[float]] = None,
    ) -> List[Dict[str, Any]]:
        """Tìm kiếm ngữ nghĩa qua Qdrant với Parent-Child expansion."""
        client = self._get_client()
        vector = query_vector if query_vector is not None else self.embed_text(query)

        conditions = [
            FieldCondition(key="chunk_type", match=MatchAny(any=["child", "legacy"]))
        ]
        if filter_source:
            conditions.append(FieldCondition(key="source", match=MatchValue(value=filter_source)))

        response = client.query_points(
            collection_name=QDRANT_COLLECTION_NAME,
            query=vector,
            limit=top_k,
            query_filter=Filter(must=conditions),
            with_payload=True,
        )
        top_candidates = response.points
        if not top_candidates:
            return []

        final_results = self._resolve_parent_results(client, top_candidates)
        final_results.sort(key=lambda x: x["score"], reverse=True)
        return final_results[:top_k]

    def get_chunks_by_ids(self, chunk_ids: List[str]) -> List[Dict[str, Any]]:
        """Lấy nội dung text của các chunk dựa trên danh sách ID."""
        client = self._get_client()
        results = client.retrieve(
            collection_name=QDRANT_COLLECTION_NAME,
            ids=chunk_ids,
            with_payload=True,
        )
        return [
            {
                "chunk_id": str(r.id),
                "text": r.payload.get("text", ""),
                **r.payload,
                "metadata": dict(r.payload),
            }
            for r in results
        ]

    def get_section_chunks(
        self,
        paper_id: Optional[str],
        section_roles: List[str],
        limit: int = 8,
    ) -> List[Dict[str, Any]]:
        """Lấy các chunk đại diện theo SectionRole (fallback cho Panoramic Co-Analyst)."""
        client = self._get_client()
        conditions: List[FieldCondition] = []
        if paper_id:
            conditions.append(FieldCondition(key="paper_id", match=MatchValue(value=paper_id)))
        if section_roles:
            conditions.append(FieldCondition(key="section_role", match=MatchAny(any=list(section_roles))))
        records, _ = client.scroll(
            collection_name=QDRANT_COLLECTION_NAME,
            scroll_filter=Filter(must=conditions) if conditions else None,
            limit=limit,
            with_payload=True,
        )
        return [
            {
                "chunk_id": str(r.id),
                "text": r.payload.get("text", ""),
                **r.payload,
                "metadata": dict(r.payload),
            }
            for r in records
        ]

    def count_points(self) -> int:
        """Đếm tổng số điểm hiện lưu trong collection Qdrant."""
        client = self._get_client()
        return int(client.count(collection_name=QDRANT_COLLECTION_NAME, exact=True).count)

    def delete_paper_chunks(self, paper_id: Optional[str] = None, source: Optional[str] = None) -> int:
        """Xóa toàn bộ chunk thuộc paper_id hoặc source khỏi Qdrant."""
        client = self._get_client()
        conditions: List[FieldCondition] = []
        if paper_id:
            conditions.append(FieldCondition(key="paper_id", match=MatchValue(value=paper_id)))
        if source:
            conditions.append(FieldCondition(key="source", match=MatchValue(value=source)))
        if not conditions:
            return 0
        flt = Filter(should=conditions) if len(conditions) > 1 else Filter(must=conditions)
        before = self.count_points()
        client.delete(collection_name=QDRANT_COLLECTION_NAME, points_selector=FilterSelector(filter=flt))
        after = self.count_points()
        return max(0, before - after)

    def close(self) -> None:
        """Đóng kết nối và dọn RAM."""
        if self._client:
            self._client.close()
            self._client = None
            logger.info("[Qdrant] Đã đóng kết nối.")
        if hasattr(self, "_model") and self._model:
            del self._model
            self._model = None
            gc.collect()
