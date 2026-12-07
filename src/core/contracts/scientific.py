"""
src/core/contracts/scientific.py — Hợp đồng ScientificClaim & CanonicalConcept (M6–M7).
"""
from dataclasses import dataclass
from typing import List, Literal, Tuple

from pydantic import BaseModel, Field

ConceptRole = Literal[
    "Problem",
    "Method",
    "Dataset",
    "Metric",
    "Baseline",
    "Assumption",
    "Limitation",
]

ClaimOrigin = Literal["author_stated", "agent_inferred"]


class ClaimExtractionInput(BaseModel):
    """Schema tối giản 6 trường (kèm chunk_ref cho batching) giao cho LLM ở M6."""

    chunk_ref: str = Field(default="", description="ID hoặc index của chunk nguồn trong lô")
    claim_text: str = Field(description="Mệnh đề khoa học cô đọng")
    claim_type: Literal["hypothesis", "method_capability", "empirical_result", "limitation"]
    modality: Literal["demonstrates", "suggests", "assumes", "restricts"]
    conditions: List[str] = Field(default_factory=list, description="Điều kiện dataset/setup/giả định")
    limitations: List[str] = Field(default_factory=list, description="Giới hạn hoặc điều kiện thất bại")
    verbatim_evidence: str = Field(description="Câu trích dẫn nguyên văn từ đoạn nguồn")


class ClaimBatchOutput(BaseModel):
    """Đầu ra có cấu trúc cho mỗi lô chunk gọi M6."""

    claims: List[ClaimExtractionInput] = Field(default_factory=list)


@dataclass(frozen=True)
class ScientificClaim:
    """Mệnh đề khoa học đã qua hậu kiểm vị trí nguyên văn."""

    claim_id: str
    paper_id: str
    claim_text: str
    claim_type: str
    modality: str
    conditions: Tuple[str, ...]
    limitations: Tuple[str, ...]
    evidence_id: str
    canonical_concept_ids: Tuple[str, ...]
    claim_origin: ClaimOrigin
    extractor_version: str
    grounding_verified: bool
    polarity: Literal["positive", "negative", "neutral"] = "positive"


@dataclass
class CanonicalConcept:
    """Khái niệm chuẩn hóa đa ngôn ngữ (EN canonical ID + EN/VI aliases)."""

    concept_id: str
    role: ConceptRole
    preferred_en: str
    alt_labels: List[str]
    status: Literal["canonical", "emergent", "merged"] = "emergent"
