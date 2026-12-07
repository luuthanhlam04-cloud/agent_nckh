"""
src/core/contracts/agent.py — Hợp đồng Trạng thái Nhận thức 3 Giá trị & Tool Operator.
"""
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, FrozenSet, List, Literal, Optional, Tuple


class EpistemicState(str, Enum):
    KNOWN_TRUE = "known_true"
    KNOWN_FALSE = "known_false"
    UNKNOWN = "unknown"


class SourceHealth(str, Enum):
    FRESH = "fresh"
    STALE = "stale"
    UNAVAILABLE = "unavailable"


RequestOrigin = Literal["user_voice", "user_text", "system"]
InfoDomain = Literal[
    "os_action",
    "personal_schedule",
    "user_preference",
    "paper_vault",
    "live_web",
    "report_export",
    "co_analysis",
    "cross_paper",
]


@dataclass
class WorkingState:
    """Trạng thái nhiệm vụ tạm thời trong 1 lượt yêu cầu."""

    trace_id: str
    request_origin: RequestOrigin
    goal_domain: InfoDomain
    subgoals: List[str] = field(default_factory=list)
    satisfied_predicates: set[str] = field(default_factory=set)
    collected_evidence_ids: List[str] = field(default_factory=list)
    epistemic_map: Dict[str, Tuple[EpistemicState, SourceHealth, str]] = field(
        default_factory=dict
    )

    def record_fact(
        self,
        key: str,
        state: EpistemicState,
        health: SourceHealth,
        coverage_scope: str = "",
    ) -> Tuple[EpistemicState, SourceHealth, str]:
        """Ghi nhận trạng thái nhận thức tuân thủ luật không suy luận phủ định khi UNAVAILABLE."""
        if health == SourceHealth.UNAVAILABLE and state == EpistemicState.KNOWN_FALSE:
            state = EpistemicState.UNKNOWN
        if state == EpistemicState.KNOWN_FALSE and (
            health != SourceHealth.FRESH or not coverage_scope.strip()
        ):
            state = EpistemicState.UNKNOWN
        entry = (state, health, coverage_scope.strip())
        self.epistemic_map[key] = entry
        return entry


@dataclass(frozen=True)
class ToolOperator:
    name: str
    supported_domains: FrozenSet[InfoDomain]
    requires: FrozenSet[str]
    provides: FrozenSet[str]
    has_external_side_effect: bool
    cost_tier: Literal[0, 1, 2]
    source_key: str = ""


@dataclass(frozen=True)
class PlanStep:
    operator_name: str
    reason: str
    cost_tier: int
    source_health: SourceHealth


@dataclass(frozen=True)
class PlanTrace:
    trace_id: str
    goal_domain: InfoDomain
    request_origin: RequestOrigin
    steps: Tuple[PlanStep, ...]
    blocked_reason: str = ""

    def format_summary(self) -> str:
        """Định dạng chuỗi suy luận ngắn gọn để hiển thị trên HUD hoặc log."""
        if self.blocked_reason:
            return f"[BLOCKED] {self.blocked_reason}"
        chain = " -> ".join(s.operator_name for s in self.steps)
        return f"[{self.goal_domain}] {chain}"


@dataclass(frozen=True)
class SideEffectRecord:
    dedup_key: str
    tool_name: str
    status: Literal["PENDING", "COMPLETED", "FAILED", "NEEDS_REVIEW"]
    external_id: Optional[str] = None
    updated_at: str = ""


@dataclass(frozen=True)
class PendingGraphSyncRecord:
    """Hàng đợi đồng bộ bù Neo4j bền vững trong SQLite."""

    id: str
    operation: Literal["UPSERT", "DELETE"]
    paper_id: str
    payload: str
    status: Literal["PENDING", "SYNCED", "FAILED"] = "PENDING"
    retry_count: int = 0
    last_error: str = ""
    created_at: str = ""
    updated_at: str = ""
