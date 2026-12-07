"""
src/core/concept_hub.py — Dynamic M7 Concept Hub Đa Ngôn Ngữ (EN Canonical ID + EN/VI Aliases).
Giữ cố định 7 vai trò thượng tầng (Problem, Method, Dataset, Metric, Baseline, Assumption, Limitation)
và hợp nhất các cách gọi tiếng Việt / tiếng Anh / viết tắt về cùng CanonicalConcept.
"""
import math
import re
import unicodedata
from typing import Any, Callable, Dict, List, Optional, Tuple

from src.core.contracts.scientific import CanonicalConcept, ConceptRole
from src.shared.rag_config import get_rag_config
from src.utils.text_normalize import normalize_for_matching

VALID_ROLES: Tuple[ConceptRole, ...] = (
    "Problem",
    "Method",
    "Dataset",
    "Metric",
    "Baseline",
    "Assumption",
    "Limitation",
)

_ACRONYM_PATTERN = re.compile(
    r"([A-Za-zÀ-ỹ][A-Za-zÀ-ỹ0-9\s\-]{3,60})\s*\(\s*([A-Za-z0-9\-]{2,15})\s*(?:[-–]\s*([A-Za-z0-9\s\-]{2,40}))?\)"
)


def _cosine(v1: List[float], v2: List[float]) -> float:
    dot = sum(a * b for a, b in zip(v1, v2))
    n1 = math.sqrt(sum(a * a for a in v1))
    n2 = math.sqrt(sum(b * b for b in v2))
    return (dot / (n1 * n2)) if n1 > 0 and n2 > 0 else 0.0


def slugify_concept_id(role: ConceptRole, preferred_en: str) -> str:
    """Tạo ID chuẩn tiếng Anh ổn định theo định dạng '<role_lower>.<slug>'."""
    ascii_txt = (
        unicodedata.normalize("NFKD", preferred_en or "concept")
        .encode("ascii", "ignore")
        .decode("ascii")
        .lower()
    )
    slug = re.sub(r"[^a-z0-9]+", "_", ascii_txt).strip("_") or "unnamed"
    return f"{role.lower()}.{slug[:48]}"


def extract_acronym_pairs(text: str) -> List[Tuple[str, str]]:
    """Phễu 1 ($0 Regex): Trích cặp (tên đầy đủ, từ viết tắt / tên tiếng Anh trong ngoặc)."""
    pairs: List[Tuple[str, str]] = []
    for m in _ACRONYM_PATTERN.finditer(text or ""):
        full = normalize_for_matching(m.group(1))
        short = normalize_for_matching(m.group(2))
        extra = normalize_for_matching(m.group(3) or "")
        if len(full.split()) >= 2:
            pairs.append((full, short))
            if extra:
                pairs.append((full, extra))
    return pairs


class ConceptHub:
    """Kho hợp nhất khái niệm đa ngôn ngữ với bộ nhớ đệm vector và hỗ trợ merge/split."""

    def __init__(
        self,
        embed_func: Optional[Callable[[str], List[float]]] = None,
        store: Optional[Any] = None,
    ) -> None:
        self._embed_func = embed_func
        self._store = store
        self._concepts: Dict[str, CanonicalConcept] = {}
        self._vectors: Dict[str, List[float]] = {}
        if store is not None and hasattr(store, "list_concept_records"):
            for rec in store.list_concept_records():
                concept = CanonicalConcept(
                    concept_id=rec["concept_id"],
                    role=rec["role"],
                    preferred_en=rec["preferred_en"],
                    alt_labels=list(rec.get("alt_labels", [])),
                    status=rec.get("status", "emergent"),
                )
                self._concepts[concept.concept_id] = concept
                if rec.get("vector"):
                    self._vectors[concept.concept_id] = list(rec["vector"])

    def register_seed_concept(self, concept: CanonicalConcept) -> CanonicalConcept:
        """Nạp trước 1 khái niệm chuẩn và cache vector (nếu có embed_func)."""
        self._concepts[concept.concept_id] = concept
        if self._embed_func and concept.concept_id not in self._vectors:
            self._vectors[concept.concept_id] = list(self._embed_func(concept.preferred_en))
        self._persist_concept(concept)
        return concept

    def _persist_concept(self, concept: CanonicalConcept) -> None:
        if self._store is not None and hasattr(self._store, "save_concept_record"):
            self._store.save_concept_record(
                concept_id=concept.concept_id,
                role=concept.role,
                preferred_en=concept.preferred_en,
                alt_labels=concept.alt_labels,
                status=concept.status,
                vector=self._vectors.get(concept.concept_id, []),
                model="hub-v1",
            )

    def learn_acronyms_from_text(self, text: str, role: ConceptRole = "Method") -> None:
        """Gom từ viết tắt xuất hiện trong văn bản vào alt_labels của khái niệm khớp."""
        for full_name, alias in extract_acronym_pairs(text):
            c = self.resolve_mention(full_name, role=role)
            for candidate in (full_name, alias):
                if candidate not in c.alt_labels:
                    c.alt_labels.append(candidate)
            self._persist_concept(c)

    def _find_exact_alias_match(self, norm_mention: str, role: ConceptRole) -> Optional[CanonicalConcept]:
        target = norm_mention.lower()
        for concept in self._concepts.values():
            if concept.role != role or concept.status == "merged":
                continue
            pool = [concept.preferred_en, *concept.alt_labels]
            if any(target == p.lower() for p in pool):
                return concept
        return None

    def resolve_mention(
        self,
        mention: str,
        role: ConceptRole,
        english_hint: Optional[str] = None,
    ) -> CanonicalConcept:
        """Quy chiếu tên nhắc tới (VI hoặc EN) vào CanonicalConcept cùng Role."""
        norm = normalize_for_matching(mention)
        exact = self._find_exact_alias_match(norm, role)
        if exact is not None:
            return exact

        cfg = get_rag_config().concept_hub
        mention_vec = list(self._embed_func(norm)) if self._embed_func else []
        best_concept: Optional[CanonicalConcept] = None
        best_sim = -1.0

        if mention_vec:
            for concept in self._concepts.values():
                if concept.role != role or concept.status == "merged":
                    continue
                c_vec = self._vectors.get(concept.concept_id)
                if not c_vec and self._embed_func:
                    c_vec = list(self._embed_func(concept.preferred_en))
                    self._vectors[concept.concept_id] = c_vec
                if c_vec:
                    sim = _cosine(mention_vec, c_vec)
                    if sim > best_sim:
                        best_sim = sim
                        best_concept = concept

        if best_concept is not None and best_sim >= cfg.link_min:
            if norm not in best_concept.alt_labels and norm.lower() != best_concept.preferred_en.lower():
                best_concept.alt_labels.append(norm)
                self._persist_concept(best_concept)
            return best_concept

        preferred_en = normalize_for_matching(english_hint or norm)
        cid = slugify_concept_id(role, preferred_en)
        suffix = 2
        while cid in self._concepts and self._concepts[cid].preferred_en.lower() != preferred_en.lower():
            cid = f"{slugify_concept_id(role, preferred_en)}_{suffix}"
            suffix += 1

        alt_labels = [norm] if norm != preferred_en else [preferred_en]
        if english_hint and preferred_en not in alt_labels:
            alt_labels.append(preferred_en)
        concept = CanonicalConcept(
            concept_id=cid,
            role=role,
            preferred_en=preferred_en,
            alt_labels=alt_labels,
            status="emergent" if best_sim < cfg.emergent_max else "canonical",
        )
        self._concepts[cid] = concept
        if mention_vec:
            self._vectors[cid] = mention_vec
        self._persist_concept(concept)
        return concept

    def find_matching_concepts(self, query_text: str) -> List[CanonicalConcept]:
        """Tìm tất cả CanonicalConcept có alt_labels hoặc preferred_en xuất hiện trong câu hỏi."""
        q_norm = normalize_for_matching(query_text).lower()
        hits: List[CanonicalConcept] = []
        for concept in self._concepts.values():
            if concept.status == "merged":
                continue
            labels = [concept.preferred_en, *concept.alt_labels]
            if any(lbl.lower() in q_norm for lbl in labels if len(lbl) >= 2):
                hits.append(concept)
        return hits

    def merge_concepts(self, keep_id: str, merge_id: str) -> CanonicalConcept:
        """Gộp hai khái niệm trùng lặp và giữ toàn bộ alt_labels về node đích."""
        if keep_id not in self._concepts or merge_id not in self._concepts:
            raise KeyError(f"Missing concept_id for merge: {keep_id}, {merge_id}")
        target = self._concepts[keep_id]
        src = self._concepts[merge_id]
        for lbl in [src.preferred_en, *src.alt_labels]:
            if lbl not in target.alt_labels:
                target.alt_labels.append(lbl)
        src.status = "merged"
        self._persist_concept(target)
        self._persist_concept(src)
        return target

    def split_concept(
        self,
        concept_id: str,
        labels_to_split: List[str],
        new_preferred_en: str,
    ) -> CanonicalConcept:
        """Tách một nhóm nhãn bị gộp nhầm ra thành CanonicalConcept độc lập mới."""
        if concept_id not in self._concepts:
            raise KeyError(f"Unknown concept_id: {concept_id}")
        parent = self._concepts[concept_id]
        split_set = {lbl.lower() for lbl in labels_to_split}
        parent.alt_labels = [lbl for lbl in parent.alt_labels if lbl.lower() not in split_set]
        new_cid = slugify_concept_id(parent.role, new_preferred_en)
        new_concept = CanonicalConcept(
            concept_id=new_cid,
            role=parent.role,
            preferred_en=new_preferred_en,
            alt_labels=list(labels_to_split),
            status="canonical",
        )
        self._concepts[new_cid] = new_concept
        if self._embed_func:
            self._vectors[new_cid] = list(self._embed_func(new_preferred_en))
        self._persist_concept(parent)
        self._persist_concept(new_concept)
        return new_concept

    def get_concept(self, concept_id: str) -> Optional[CanonicalConcept]:
        """Lấy khái niệm theo concept_id."""
        return self._concepts.get(concept_id)
