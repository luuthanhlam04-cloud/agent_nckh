"""
hybrid_rag.py - Tầng Dữ liệu Lai Kép (Facade & Coordinator cho Qdrant + Neo4j).
Giữ nguyên các export công khai (QDRANT_PATH, QDRANT_COLLECTION_NAME,
EmbeddingDimensionMismatch, QdrantManager, Neo4jManager, HybridRAG) để tương thích 100%.
"""
import gc
import hashlib
import json
import logging
import time
from typing import Any, Dict, List, Optional

from src.db.neo4j_manager import Neo4jManager
from src.db.reranker import get_reranker
from src.db.qdrant_manager import (
    QDRANT_COLLECTION_NAME,
    QDRANT_PATH,
    EmbeddingDimensionMismatch,
    QdrantManager,
)
from src.shared.rag_config import get_rag_config

logger = logging.getLogger("HybridRAG")

GRAPH_RESULT_SCORE_BOOST = 0.85

__all__ = [
    "QDRANT_COLLECTION_NAME",
    "QDRANT_PATH",
    "GRAPH_RESULT_SCORE_BOOST",
    "EmbeddingDimensionMismatch",
    "QdrantManager",
    "Neo4jManager",
    "HybridRAG",
]


class HybridRAG:
    """Điều phối toàn bộ luồng dữ liệu lai giữa Qdrant và Neo4j."""

    def __init__(
        self,
        qdrant: Optional[QdrantManager] = None,
        neo4j: Optional[Neo4jManager] = None,
        memory_store: Any = None,
    ) -> None:
        self.qdrant = qdrant or QdrantManager()
        self.neo4j = neo4j or Neo4jManager()
        self._memory_store = memory_store
        logger.info("[HybridRAG] Khởi tạo thành công.")

    def set_memory_store(self, memory_store: Any) -> None:
        """Gắn SQLiteMemoryStore sau khi init để kích hoạt pending_graph_sync."""
        self._memory_store = memory_store

    def _sync_entities_to_neo4j(
        self,
        chunks: List[Dict[str, Any]],
        chunk_ids: List[str],
        entities: List[Dict[str, Any]],
    ) -> List[str]:
        node_results: List[str] = []
        for entity in entities:
            entity_name_lower = entity["name"].lower()
            relevant_ids = [
                chunk_ids[i]
                for i, c in enumerate(chunks)
                if entity_name_lower in c.get("text", "").lower()
            ]
            assigned_ids = relevant_ids if relevant_ids else chunk_ids
            node_id = self.neo4j.upsert_node(
                node_type=entity.get("type", "Concept"),
                name=entity["name"],
                properties={"description": entity.get("description", "")},
                qdrant_chunk_ids=assigned_ids,
            )
            node_results.append(node_id)
        return node_results

    def _sync_relationships_to_neo4j(
        self, relationships: Optional[List[Dict[str, Any]]]
    ) -> int:
        if not relationships:
            return 0
        logger.info("[HybridRAG] Tạo %d relationships trên Neo4j...", len(relationships))
        for rel in relationships:
            try:
                self.neo4j.upsert_relationship(
                    from_name=rel["from"],
                    from_type=rel.get("from_type", "Concept"),
                    to_name=rel["to"],
                    to_type=rel.get("to_type", "Concept"),
                    rel_type=rel.get("rel", "RELATED_TO"),
                    properties=rel.get("properties", {}),
                )
            except Exception as e:
                logger.warning("[HybridRAG] Bỏ qua relationship lỗi: %s", e)
        return len(relationships)

    def ingest_document(
        self,
        chunks: List[Dict[str, Any]],
        entities: List[Dict[str, Any]],
        relationships: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """Pipeline nạp tài liệu học thuật vào hệ thống lai Qdrant + Neo4j."""
        from src.db.knowledge_filter import KnowledgeFilter

        chunks, stats = KnowledgeFilter.filter_and_normalize(chunks)
        if not chunks:
            logger.warning("[HybridRAG] Tất cả chunks đều bị loại bỏ bởi Knowledge Filter.")
            return {
                "status": "failed",
                "reason": "Tất cả chunks không hợp lệ",
                "filter_stats": stats,
            }

        logger.info("[HybridRAG] Bắt đầu nạp %d chunks vào Qdrant...", len(chunks))
        chunk_ids = self.qdrant.upsert_chunks(chunks)

        logger.info("[HybridRAG] Đồng bộ %d entities lên Neo4j Cloud...", len(entities))
        node_results = self._sync_entities_to_neo4j(chunks, chunk_ids, entities)
        rel_count = self._sync_relationships_to_neo4j(relationships)

        summary = {
            "chunks_stored": len(chunk_ids),
            "nodes_created": len(node_results),
            "relationships_created": rel_count,
            "chunk_ids_sample": chunk_ids[:3],
            "filter_stats": stats,
        }
        logger.info("[HybridRAG] Nạp xong! Tóm tắt: %s", summary)
        return summary

    def ingest_document_dual_write(
        self,
        chunks: List[Dict[str, Any]],
        reindex_run_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Nạp tài liệu song song vào Qdrant (Vector) và Neo4j (Physical Tree + Pending Sync)."""
        if not chunks:
            return {"status": "empty", "chunks_stored": 0}

        chunk_ids = self.qdrant.upsert_chunks(chunks)
        source_name = chunks[0].get("source", "Document")
        paper_id = chunks[0].get("metadata", {}).get("paper_id") or source_name
        neo4j_nodes, sync_err = self._write_physical_tree(
            source_name, chunks, chunk_ids, reindex_run_id=reindex_run_id
        )

        neo4j_status = "SYNCED"
        verified = False
        if not sync_err and neo4j_nodes > 0:
            try:
                verified = self.neo4j.verify_paper_exists(source_name)
            except Exception as exc:
                sync_err = str(exc)

        if sync_err or not verified:
            neo4j_status = "PENDING_SYNC"
            if self._memory_store is not None and hasattr(self._memory_store, "enqueue_graph_sync"):
                sync_id = f"sync_{hashlib.sha1(f'UPSERT:{paper_id}'.encode('utf-8')).hexdigest()[:16]}"
                self._memory_store.enqueue_graph_sync(
                    sync_id=sync_id,
                    operation="UPSERT",
                    paper_id=paper_id,
                    payload=self._build_sync_payload(source_name, paper_id, chunks, chunk_ids),
                    last_error=sync_err or "Neo4j verify failed",
                )

        return {
            "status": "success",
            "chunks_stored": len(chunk_ids),
            "neo4j_nodes": neo4j_nodes,
            "neo4j_status": neo4j_status,
            "source": source_name,
        }

    @staticmethod
    def _build_sync_payload(
        source_name: str, paper_id: str, chunks: List[Dict[str, Any]], chunk_ids: List[str]
    ) -> Dict[str, Any]:
        return {
            "source_name": source_name,
            "paper_id": paper_id,
            "items": [
                {
                    "chunk_id": chunk_ids[i],
                    "section_title": c.get("metadata", {}).get("section_title", "General") or "General",
                    "preview": c.get("text", "")[:120],
                }
                for i, c in enumerate(chunks)
            ],
        }

    def _write_physical_tree(
        self,
        source_name: str,
        chunks: List[Dict[str, Any]],
        chunk_ids: List[str],
        reindex_run_id: Optional[str] = None,
    ) -> tuple[int, str]:
        neo4j_nodes = 0
        try:
            paper_props: Dict[str, Any] = {"total_chunks": len(chunks)}
            if reindex_run_id:
                paper_props["reindex_run_id"] = reindex_run_id
            self.neo4j.upsert_node("Paper", source_name, paper_props, qdrant_chunk_ids=chunk_ids)
            neo4j_nodes += 1

            sections_map: Dict[str, List[tuple[str, str]]] = {}
            for i, c in enumerate(chunks):
                sec = c.get("metadata", {}).get("section_title", "General") or "General"
                sections_map.setdefault(sec, []).append((chunk_ids[i], c.get("text", "")[:120]))

            for sec_name, c_list in sections_map.items():
                sec_node = f"{source_name}::{sec_name}"
                sec_props: Dict[str, Any] = {"section_title": sec_name, "paper": source_name}
                if reindex_run_id:
                    sec_props["reindex_run_id"] = reindex_run_id
                self.neo4j.upsert_node("Section", sec_node, sec_props, qdrant_chunk_ids=[x[0] for x in c_list])
                self.neo4j.upsert_relationship(source_name, "Paper", sec_node, "Section", "HAS_SECTION")
                neo4j_nodes += 1

                for cid, preview in c_list:
                    chk_node = f"Chunk::{cid[:8]}"
                    chk_props: Dict[str, Any] = {"preview": preview, "qdrant_id": cid}
                    if reindex_run_id:
                        chk_props["reindex_run_id"] = reindex_run_id
                    self.neo4j.upsert_node("Chunk", chk_node, chk_props, qdrant_chunk_ids=[cid])
                    self.neo4j.upsert_relationship(sec_node, "Section", chk_node, "Chunk", "HAS_CHUNK")
                    neo4j_nodes += 1
            return neo4j_nodes, ""
        except Exception as e:
            logger.warning("[HybridRAG] Dual-write Neo4j fallback -> pending_graph_sync: %s", e)
            return neo4j_nodes, str(e)

    def delete_document(self, paper_id: str, source_name: str = "") -> Dict[str, Any]:
        """Xóa tài liệu trên Qdrant & Neo4j (ghi nhận pending DELETE nếu Neo4j rớt)."""
        target = source_name or paper_id
        qdrant_deleted = self.qdrant.delete_paper_chunks(paper_id=paper_id, source=source_name or None)
        neo4j_status = "SYNCED"
        try:
            self.neo4j.delete_paper_graph(target)
        except Exception as exc:
            neo4j_status = "PENDING_SYNC"
            if self._memory_store is not None and hasattr(self._memory_store, "enqueue_graph_sync"):
                sync_id = f"sync_{hashlib.sha1(f'DELETE:{target}'.encode('utf-8')).hexdigest()[:16]}"
                self._memory_store.enqueue_graph_sync(
                    sync_id=sync_id, operation="DELETE", paper_id=paper_id,
                    payload={"source_name": target, "paper_id": paper_id}, last_error=str(exc),
                )
        return {"qdrant_deleted": qdrant_deleted, "neo4j_status": neo4j_status}

    def reconcile_pending_graph_sync(self, limit: int = 20) -> Dict[str, int]:
        """Đồng bộ bù các tác vụ Neo4j đang chờ trong SQLite pending_graph_sync."""
        stats = {"processed": 0, "synced": 0, "failed": 0}
        if self._memory_store is None or not hasattr(self._memory_store, "list_pending_graph_sync"):
            return stats
        for rec in self._memory_store.list_pending_graph_sync(limit=limit):
            stats["processed"] += 1
            try:
                data = json.loads(rec.payload)
                if rec.operation == "DELETE":
                    target = data.get("source_name") or rec.paper_id
                    self.neo4j.delete_paper_graph(target)
                    if not self.neo4j.verify_paper_exists(target):
                        self._memory_store.mark_graph_sync_synced(rec.id)
                        stats["synced"] += 1
                    else:
                        self._memory_store.mark_graph_sync_retry(rec.id, "Paper still present after delete")
                        stats["failed"] += 1
                else:
                    items = data.get("items", [])
                    src = data.get("source_name") or rec.paper_id
                    fake_chunks = [
                        {"text": it.get("preview", ""), "metadata": {"section_title": it.get("section_title", "General")}}
                        for it in items
                    ]
                    cids = [it.get("chunk_id", "") for it in items]
                    nodes, err = self._write_physical_tree(src, fake_chunks, cids)
                    if not err and nodes > 0 and self.neo4j.verify_paper_exists(src):
                        self._memory_store.mark_graph_sync_synced(rec.id)
                        stats["synced"] += 1
                    else:
                        self._memory_store.mark_graph_sync_retry(rec.id, err or "Verification failed")
                        stats["failed"] += 1
            except Exception as exc:
                self._memory_store.mark_graph_sync_retry(rec.id, str(exc))
                stats["failed"] += 1
        return stats

    def retrieve_context(
        self,
        query: str,
        top_k: int = 5,
        metrics: Any = None,
        query_vector: Optional[List[float]] = None,
    ) -> List[Dict[str, Any]]:
        """Luồng truy xuất lai kép theo đặc tả, sử dụng Reranker."""
        config = get_rag_config()
        wide_k = top_k * config.retrieval.wide_factor

        t0 = time.perf_counter()
        vector_results = self.qdrant.search(
            query, top_k=wide_k, query_vector=query_vector
        )
        qdrant_ms = (time.perf_counter() - t0) * 1000
        if metrics:
            metrics.add_trace_event("qdrant", qdrant_ms, chunks=len(vector_results))

        graph_results: List[Dict[str, Any]] = []
        t1 = time.perf_counter()
        try:
            graph_chunk_ids = self.neo4j.query_entity_chunk_ids(keyword=query)
            if graph_chunk_ids:
                graph_results = self.qdrant.get_chunks_by_ids(graph_chunk_ids[:wide_k])
                for r in graph_results:
                    r["score"] = r.get("score", GRAPH_RESULT_SCORE_BOOST)
                    r["source_method"] = "graph"
        except (ValueError, Exception) as e:
            logger.warning(
                "[HybridRAG] Neo4j không khả dụng, chỉ dùng vector search: %s", e
            )
        neo4j_ms = (time.perf_counter() - t1) * 1000
        if metrics:
            metrics.add_trace_event("neo4j", neo4j_ms, chunks=len(graph_results))

        for r in vector_results:
            r["source_method"] = "vector"

        merged = self._merge_unique_chunks(graph_results, vector_results, metrics)
        t3 = time.perf_counter()
        top_results = get_reranker().rerank(query=query, chunks=merged, top_k=top_k)
        for i, chunk in enumerate(top_results):
            chunk["rank_after"] = i + 1
        rerank_ms = (time.perf_counter() - t3) * 1000
        if metrics:
            metrics.add_trace_event(
                "rerank",
                rerank_ms,
                provider=config.reranker.provider,
                chunks_returned=len(top_results),
            )
        return top_results

    @staticmethod
    def _merge_unique_chunks(
        graph_results: List[Dict[str, Any]],
        vector_results: List[Dict[str, Any]],
        metrics: Any,
    ) -> List[Dict[str, Any]]:
        t2 = time.perf_counter()
        seen_ids: set[str] = set()
        merged: List[Dict[str, Any]] = []
        for r in graph_results + vector_results:
            cid = r.get("chunk_id", "")
            if cid not in seen_ids:
                seen_ids.add(cid)
                merged.append(r)
        for i, chunk in enumerate(merged):
            chunk["rank_before"] = i + 1
        merge_ms = (time.perf_counter() - t2) * 1000
        if metrics:
            metrics.add_trace_event(
                "merge",
                merge_ms,
                chunks_before_merge=len(graph_results) + len(vector_results),
                unique_chunks=len(merged),
            )
        return merged

    def close(self) -> None:
        """Dọn dẹp tài nguyên sau mỗi phiên làm việc."""
        self.qdrant.close()
        self.neo4j.close()
        gc.collect()
        logger.info("[HybridRAG] Đã giải phóng toàn bộ kết nối database.")
