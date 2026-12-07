"""
src/services/cross_paper.py — Suy diễn Đối chiếu Đa Bài Báo Có Điều Kiện (Tất định).
Phân biệt rõ: direct_contradiction vs condition_divergence vs supports vs undetermined.
"""
from dataclasses import dataclass
from typing import Dict, List, Literal, Optional, Sequence, Tuple

from src.core.contracts.scientific import ScientificClaim
from src.services.canvas_exporter import CanvasExporter
from src.utils.text_normalize import normalize_for_matching

CrossRelation = Literal[
    "supports",
    "direct_contradiction",
    "condition_divergence",
    "scope_divergence",
    "undetermined",
]


@dataclass(frozen=True)
class CrossPaperComparison:
    paper_a: str
    paper_b: str
    claim_a_id: str
    claim_b_id: str
    shared_concepts: Tuple[str, ...]
    relation: CrossRelation
    reason: str


def _normalize_conditions(conditions: Sequence[str]) -> set[str]:
    return {normalize_for_matching(c).lower() for c in conditions if c and c.strip()}


def compare_claim_pair(
    claim_a: ScientificClaim,
    claim_b: ScientificClaim,
) -> CrossPaperComparison:
    """So sánh 2 ScientificClaim dựa trên concept chung, polarity/modality và điều kiện thí nghiệm."""
    shared = tuple(sorted(set(claim_a.canonical_concept_ids) & set(claim_b.canonical_concept_ids)))
    cond_a = _normalize_conditions(claim_a.conditions)
    cond_b = _normalize_conditions(claim_b.conditions)

    opposing = (
        (claim_a.polarity != claim_b.polarity)
        or (claim_a.modality == "demonstrates" and claim_b.modality == "restricts")
        or (claim_a.modality == "restricts" and claim_b.modality == "demonstrates")
    )

    if not opposing:
        return CrossPaperComparison(
            paper_a=claim_a.paper_id,
            paper_b=claim_b.paper_id,
            claim_a_id=claim_a.claim_id,
            claim_b_id=claim_b.claim_id,
            shared_concepts=shared,
            relation="supports",
            reason="Cùng chiều luận điểm trên khái niệm chung.",
        )

    if not cond_a or not cond_b:
        return CrossPaperComparison(
            paper_a=claim_a.paper_id,
            paper_b=claim_b.paper_id,
            claim_a_id=claim_a.claim_id,
            claim_b_id=claim_b.claim_id,
            shared_concepts=shared,
            relation="undetermined",
            reason="Thiếu điều kiện thực nghiệm rõ ràng để phân định mâu thuẫn hay lệch miền.",
        )

    overlap = cond_a & cond_b
    differing_both_sides = bool(cond_a - cond_b) and bool(cond_b - cond_a)
    if not overlap or differing_both_sides:
        is_scope = any(
            k in " ".join(cond_a | cond_b) for k in ("scope:", "domain:", "population:", "phạm vi:")
        )
        relation: CrossRelation = "scope_divergence" if is_scope else "condition_divergence"
        return CrossPaperComparison(
            paper_a=claim_a.paper_id,
            paper_b=claim_b.paper_id,
            claim_a_id=claim_a.claim_id,
            claim_b_id=claim_b.claim_id,
            shared_concepts=shared,
            relation=relation,
            reason=f"Khác miền điều kiện/phạm vi ({sorted(cond_a)} vs {sorted(cond_b)}).",
        )

    return CrossPaperComparison(
        paper_a=claim_a.paper_id,
        paper_b=claim_b.paper_id,
        claim_a_id=claim_a.claim_id,
        claim_b_id=claim_b.claim_id,
        shared_concepts=shared,
        relation="direct_contradiction",
        reason=f"Trái chiều trên cùng điều kiện {sorted(overlap)}.",
    )


class CrossPaperService:
    """So sánh tập hợp ScientificClaim đa bài báo và xuất Obsidian Canvas."""

    def __init__(self, vault_path: Optional[str] = None) -> None:
        self._canvas = CanvasExporter(vault_path) if vault_path else None

    def compare_claims(
        self,
        claims: Sequence[ScientificClaim],
        topic: str = "Cross-Paper Analysis",
        export_canvas: bool = False,
    ) -> Tuple[List[CrossPaperComparison], Optional[str]]:
        """Đối chiếu tất cả các cặp claim khác paper có chung CanonicalConcept."""
        comparisons: List[CrossPaperComparison] = []
        for i in range(len(claims)):
            for j in range(i + 1, len(claims)):
                ca, cb = claims[i], claims[j]
                if ca.paper_id == cb.paper_id:
                    continue
                if not (set(ca.canonical_concept_ids) & set(cb.canonical_concept_ids)):
                    continue
                comparisons.append(compare_claim_pair(ca, cb))

        canvas_path_str: Optional[str] = None
        if export_canvas and self._canvas is not None and comparisons:
            paper_map: Dict[str, Dict[str, str]] = {}
            for c in claims:
                paper_map.setdefault(c.paper_id, {"paper_id": c.paper_id, "title": c.paper_id, "summary": c.claim_text})
            out = self._canvas.export_comparison_canvas(
                topic=topic,
                papers=list(paper_map.values()),
                comparisons=[
                    {"paper_a": cmp_i.paper_a, "paper_b": cmp_i.paper_b, "relation": cmp_i.relation, "reason": cmp_i.reason}
                    for cmp_i in comparisons
                ],
            )
            canvas_path_str = str(out)
        return comparisons, canvas_path_str
