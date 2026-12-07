"""
neo4j_manager.py — Neo4j Cloud Knowledge Graph Adapter (Layer 3: Infrastructure).
"""
import gc
import logging
import re
import uuid
from typing import Any, Dict, List, Optional

from neo4j import Driver, GraphDatabase

from src.core.contracts.scientific import ScientificClaim
from src.shared.config import NEO4J_PASSWORD, NEO4J_URI, NEO4J_USERNAME

logger = logging.getLogger("HybridRAG")

_IDENTIFIER_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")

ALLOWED_NODE_LABELS = frozenset(
    {
        "Paper",
        "Section",
        "Chunk",
        "ScientificClaim",
        "CanonicalConcept",
        "Concept",
        "Entity",
        "Finding",
        "Method",
        "Dataset",
        "Metric",
        "Problem",
        "Baseline",
        "Assumption",
        "Limitation",
        "Author",
    }
)

ALLOWED_REL_TYPES = frozenset(
    {
        "HAS_SECTION",
        "HAS_CHUNK",
        "MENTIONS",
        "SUPPORTS",
        "CONTRADICTS",
        "USES",
        "USES_METHOD",
        "ON_DATASET",
        "EVALUATED_BY",
        "ADDRESSES",
        "UNDER_ASSUMPTION",
        "HAS_LIMITATION",
        "DENOTES",
        "RELATED_TO",
    }
)


def validate_node_label(label: str) -> str:
    """Chặn Cypher label injection bằng whitelist cố định và regex định danh."""
    clean = (label or "").strip()
    if clean not in ALLOWED_NODE_LABELS or not _IDENTIFIER_RE.match(clean):
        raise ValueError(
            f"[Neo4j] Rejected unsafe or unknown node label: '{label}'."
        )
    return clean


def validate_rel_type(rel_type: str) -> str:
    """Chặn Cypher relationship-type injection bằng whitelist cố định."""
    clean = (rel_type or "").strip()
    if clean not in ALLOWED_REL_TYPES or not _IDENTIFIER_RE.match(clean):
        raise ValueError(
            f"[Neo4j] Rejected unsafe or unknown relationship type: '{rel_type}'."
        )
    return clean


class Neo4jManager:
    """
    Quản lý Graph Database Neo4j Aura Free Tier trên đám mây.
    - Kết nối qua URI (neo4j+s://) từ file .env.
    - Mỗi Node chứa property 'qdrant_chunk_ids' để đồng bộ chéo với Qdrant.
    """

    VALID_NODE_TYPES = ALLOWED_NODE_LABELS

    def __init__(self) -> None:
        self._driver: Optional[Driver] = None

    def _get_driver(self) -> Driver:
        """Lazy-init driver để tránh kết nối khi không cần."""
        if self._driver is None:
            neo4j_pw = NEO4J_PASSWORD
            is_placeholder = (
                not NEO4J_URI
                or not neo4j_pw
                or "diền" in NEO4J_URI.lower()
                or "diền" in neo4j_pw.lower()
            )
            if is_placeholder:
                raise ValueError(
                    "[Neo4j] Thiếu thông tin kết nối hoặc còn dùng template placeholder. "
                    "Hãy điền NEO4J_URI, NEO4J_USERNAME, NEO4J_PASSWORD vào file .env"
                )
            self._driver = GraphDatabase.driver(
                NEO4J_URI, auth=(NEO4J_USERNAME, NEO4J_PASSWORD)
            )
            self._driver.verify_connectivity()
            logger.info("[Neo4j] Đã kết nối thành công đến: %s", NEO4J_URI)
        return self._driver

    def upsert_node(
        self,
        node_type: str,
        name: str,
        properties: Dict[str, Any],
        qdrant_chunk_ids: Optional[List[str]] = None,
    ) -> str:
        """Tạo hoặc cập nhật một Node trong đồ thị tri thức."""
        safe_type = validate_node_label(node_type)

        driver = self._get_driver()
        node_id = str(uuid.uuid4())
        props = {
            "node_id": node_id,
            "name": name,
            "qdrant_chunk_ids": qdrant_chunk_ids or [],
            **properties,
        }

        query = f"""
        MERGE (n:{safe_type} {{name: $name}})
        ON CREATE SET n += $props, n.created_at = datetime()
        ON MATCH  SET n.qdrant_chunk_ids = $chunk_ids,
                      n.reindex_run_id = coalesce($reindex_run_id, n.reindex_run_id),
                      n.updated_at = datetime()
        RETURN n.node_id AS node_id
        """
        with driver.session() as session:
            result = session.run(
                query,
                name=name,
                props=props,
                chunk_ids=qdrant_chunk_ids or [],
                reindex_run_id=properties.get("reindex_run_id"),
            )
            record = result.single()
            actual_id = record["node_id"] if record else node_id

        logger.info(
            "[Neo4j] UPSERT Node [%s] '%s' | chunk_ids: %d IDs",
            node_type,
            name,
            len(qdrant_chunk_ids or []),
        )
        return actual_id

    def upsert_relationship(
        self,
        from_name: str,
        from_type: str,
        to_name: str,
        to_type: str,
        rel_type: str,
        properties: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Tạo hoặc cập nhật một cạnh (Relationship) giữa hai Node."""
        safe_from_type = validate_node_label(from_type)
        safe_to_type = validate_node_label(to_type)
        safe_rel_type = validate_rel_type(rel_type)

        driver = self._get_driver()
        props = properties or {}
        query = f"""
        MATCH (a:{safe_from_type} {{name: $from_name}})
        MATCH (b:{safe_to_type}  {{name: $to_name}})
        MERGE (a)-[r:{safe_rel_type}]->(b)
        ON CREATE SET r += $props, r.created_at = datetime()
        ON MATCH  SET r.updated_at = datetime()
        """
        with driver.session() as session:
            session.run(query, from_name=from_name, to_name=to_name, props=props)

        logger.info(
            "[Neo4j] MERGE REL [%s:'%s']-[:%s]->[%s:'%s']",
            from_type,
            from_name,
            rel_type,
            to_type,
            to_name,
        )

    def upsert_entities(
        self,
        entities: List[Dict[str, Any]],
        relationships: List[Dict[str, Any]],
    ) -> None:
        """Upsert danh sách entities và relationships từ EntityExtractor."""
        try:
            for ent in entities:
                self.upsert_node(
                    node_type=ent.get("label", "Concept"),
                    name=ent.get("id", ""),
                    properties=ent.get("properties", {}),
                    qdrant_chunk_ids=None,
                )
            for rel in relationships:
                self.upsert_relationship(
                    from_name=rel.get("source", ""),
                    from_type=rel.get("from_type", "Concept"),
                    to_name=rel.get("target", ""),
                    to_type=rel.get("to_type", "Concept"),
                    rel_type=rel.get("type", "RELATED_TO"),
                )
            logger.info(
                "[Neo4j] Đã upsert %d entities và %d relationships.",
                len(entities),
                len(relationships),
            )
        except Exception as e:
            logger.error("[Neo4j] Lỗi upsert_entities: %s", e)

    def upsert_canonical_concept(
        self,
        concept: Any,
        qdrant_chunk_ids: Optional[List[str]] = None,
    ) -> str:
        """Lưu CanonicalConcept (EN preferred_en + EN/VI alt_labels) lên Neo4j."""
        return self.upsert_node(
            node_type="CanonicalConcept",
            name=concept.concept_id,
            properties={
                "concept_id": concept.concept_id,
                "role": concept.role,
                "preferred_en": concept.preferred_en,
                "alt_labels": list(concept.alt_labels),
                "status": concept.status,
            },
            qdrant_chunk_ids=qdrant_chunk_ids or [],
        )

    def upsert_scientific_claim(self, claim: Any, span: Any) -> str:
        """Chỉ ghi ScientificClaim đã qua kiểm định grounding_verified == True."""
        if not getattr(claim, "grounding_verified", False):
            raise ValueError(f"[Neo4j] Từ chối ghi ScientificClaim chưa qua grounding: {claim.claim_id}")
        claim_node_id = self.upsert_node(
            node_type="ScientificClaim",
            name=claim.claim_id,
            properties={
                "paper_id": claim.paper_id,
                "claim_text": claim.claim_text,
                "claim_type": claim.claim_type,
                "modality": claim.modality,
                "polarity": claim.polarity,
                "conditions": list(claim.conditions),
                "limitations": list(claim.limitations),
                "evidence_id": span.evidence_id,
                "claim_origin": claim.claim_origin,
                "extractor_version": claim.extractor_version,
                "section_role": span.section_role,
                "page": span.page,
                "grounding_verified": True,
            },
            qdrant_chunk_ids=[span.chunk_id, *span.child_chunk_ids],
        )
        for cid in claim.canonical_concept_ids:
            try:
                self.upsert_relationship(
                    from_name=claim.claim_id,
                    from_type="ScientificClaim",
                    to_name=cid,
                    to_type="CanonicalConcept",
                    rel_type="DENOTES",
                )
            except Exception as e:
                logger.debug("[Neo4j] Bỏ qua link concept %s: %s", cid, e)
        return claim_node_id

    def get_panoramic_sections(self, paper_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """Lấy bản đồ đại diện các Section trục từ Neo4j cho Panoramic Co-Analyst."""
        driver = self._get_driver()
        if paper_id:
            query = (
                "MATCH (p:Paper)-[:HAS_SECTION]->(s:Section) "
                "WHERE p.name CONTAINS $paper_id "
                "RETURN s.section_title AS section_title, s.qdrant_chunk_ids AS chunk_ids "
                "LIMIT 16"
            )
            params: Dict[str, Any] = {"paper_id": paper_id}
        else:
            query = (
                "MATCH (s:Section) "
                "RETURN s.section_title AS section_title, s.qdrant_chunk_ids AS chunk_ids "
                "LIMIT 16"
            )
            params = {}
        rows: List[Dict[str, Any]] = []
        with driver.session() as session:
            for rec in session.run(query, **params):
                rows.append(
                    {
                        "section_title": rec.get("section_title", ""),
                        "chunk_ids": rec.get("chunk_ids", []) or [],
                    }
                )
        return rows

    def query_entity_chunk_ids(
        self,
        keyword: str,
        node_type: Optional[str] = None,
        extra_aliases: Optional[List[str]] = None,
    ) -> List[str]:
        """Tìm kiếm Node (ưu tiên CanonicalConcept alt_labels EN/VI) và trả về chunk_ids."""
        driver = self._get_driver()
        type_filter = f":{validate_node_label(node_type)}" if node_type else ""
        terms = [keyword.strip()] + [a.strip() for a in (extra_aliases or []) if a.strip()]
        tokens = [t.lower() for t in re.split(r"[\s,?;:()]+", keyword or "") if len(t) >= 3]
        candidates = list(dict.fromkeys([t.lower() for t in terms if t] + tokens[:8]))

        query = f"""
        MATCH (n{type_filter})
        WHERE ANY(term IN $terms WHERE
            toLower(coalesce(n.name, '')) CONTAINS term
            OR toLower(coalesce(n.preferred_en, '')) CONTAINS term
            OR toLower(coalesce(n.description, '')) CONTAINS term
            OR ANY(lbl IN coalesce(n.alt_labels, []) WHERE toLower(lbl) CONTAINS term)
        )
        RETURN n.qdrant_chunk_ids AS chunk_ids
        LIMIT 12
        """
        all_ids: List[str] = []
        with driver.session() as session:
            for record in session.run(query, terms=candidates or [""]):
                all_ids.extend(record.get("chunk_ids", []) or [])

        seen: set[str] = set()
        unique_ids = [x for x in all_ids if not (x in seen or seen.add(x))]
        logger.info("[Neo4j] Query '%s' -> %d chunk IDs.", keyword[:40], len(unique_ids))
        return unique_ids

    def verify_paper_exists(self, paper_name: str) -> bool:
        """Xác minh node :Paper thực sự tồn tại trên Neo4j trước khi chốt SYNCED."""
        driver = self._get_driver()
        with driver.session() as session:
            rec = session.run(
                "MATCH (p:Paper {name: $name}) RETURN count(p) AS cnt", name=paper_name
            ).single()
            return bool(rec and int(rec.get("cnt", 0)) > 0)

    def delete_paper_graph(self, paper_name: str) -> int:
        """Xóa toàn bộ Paper -> Section -> Chunk và ScientificClaim của paper trên Neo4j."""
        driver = self._get_driver()
        q1 = (
            "MATCH (p:Paper {name: $name}) "
            "OPTIONAL MATCH (p)-[:HAS_SECTION]->(s:Section) "
            "OPTIONAL MATCH (s)-[:HAS_CHUNK]->(c:Chunk) "
            "DETACH DELETE p, s, c RETURN count(c) AS cnt"
        )
        q2 = "MATCH (cl:ScientificClaim {paper_id: $name}) DETACH DELETE cl"
        with driver.session() as session:
            rec = session.run(q1, name=paper_name).single()
            session.run(q2, name=paper_name)
            return int(rec.get("cnt", 0)) if rec else 0

    def cleanup_stale_paper_chunks(self, paper_name: str, reindex_run_id: str) -> int:
        """Dọn các :Chunk mồ côi của paper có reindex_run_id cũ sau khi reindex xong."""
        driver = self._get_driver()
        q = (
            "MATCH (p:Paper {name: $name})-[:HAS_SECTION]->(s:Section)-[:HAS_CHUNK]->(c:Chunk) "
            "WHERE coalesce(c.reindex_run_id, '') <> $run_id DETACH DELETE c RETURN count(c) AS cnt"
        )
        with driver.session() as session:
            rec = session.run(q, name=paper_name, run_id=reindex_run_id).single()
            return int(rec.get("cnt", 0)) if rec else 0

    def query_scientific_claims(
        self,
        topic: Optional[str] = None,
        paper_ids: Optional[List[str]] = None,
        limit: int = 40,
    ) -> List[ScientificClaim]:
        """Truy vấn các ScientificClaim đã grounding trên Neo4j để đối chiếu đa bài báo."""
        driver = self._get_driver()
        terms = [t.lower() for t in re.split(r"[\s,?;:()]+", topic or "") if len(t) >= 3][:8]
        q = (
            "MATCH (c:ScientificClaim) "
            "WHERE ($pids IS NULL OR c.paper_id IN $pids) "
            "OPTIONAL MATCH (c)-[:DENOTES]->(k:CanonicalConcept) "
            "RETURN c, collect(DISTINCT k.concept_id) AS cids LIMIT $lim"
        )
        claims: List[ScientificClaim] = []
        with driver.session() as session:
            for rec in session.run(q, pids=paper_ids, lim=limit):
                node = rec.get("c") or {}
                cids = [str(x) for x in (rec.get("cids") or []) if x]
                text_blob = f"{node.get('claim_text', '')} {' '.join(node.get('conditions', []) or [])}".lower()
                if terms and not any(t in text_blob or t in " ".join(cids).lower() for t in terms):
                    continue
                claims.append(
                    ScientificClaim(
                        claim_id=str(node.get("name", "")),
                        paper_id=str(node.get("paper_id", "")),
                        claim_text=str(node.get("claim_text", "")),
                        claim_type=node.get("claim_type", "empirical_result"),
                        modality=node.get("modality", "demonstrates"),
                        conditions=tuple(node.get("conditions") or ()),
                        limitations=tuple(node.get("limitations") or ()),
                        evidence_id=str(node.get("evidence_id", "")),
                        canonical_concept_ids=tuple(cids),
                        claim_origin=node.get("claim_origin", "author_stated"),
                        extractor_version=str(node.get("extractor_version", "m6-v1")),
                        grounding_verified=bool(node.get("grounding_verified", True)),
                        polarity=node.get("polarity", "positive"),
                    )
                )
        return claims

    def close(self) -> None:
        """Đóng kết nối ngay sau khi dùng xong để tránh giữ lock TCP."""
        if self._driver:
            self._driver.close()
            self._driver = None
            gc.collect()
            logger.info("[Neo4j] Đã đóng kết nối.")
