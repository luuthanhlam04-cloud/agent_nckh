"""
src/core/tool_registry.py — Bộ lập lịch & chọn công cụ dạng bảng khai báo (Declarative KR&R Planner).
Áp dụng:
  1. User-Origin Invariant: từ chối mọi side-effect tool khi request_origin == "system".
  2. Khớp domain -> Nối precondition độ sâu <= 2 -> Ưu tiên SourceHealth.FRESH -> Tie-break cost_tier thấp nhất.
"""
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from src.core.contracts.agent import (
    InfoDomain,
    PlanStep,
    PlanTrace,
    RequestOrigin,
    SourceHealth,
    ToolOperator,
    WorkingState,
)

DEFAULT_OPERATORS: Tuple[ToolOperator, ...] = (
    ToolOperator(
        name="memory_read",
        supported_domains=frozenset({"user_preference"}),
        requires=frozenset(),
        provides=frozenset({"user_profile"}),
        has_external_side_effect=False,
        cost_tier=0,
        source_key="memory_store",
    ),
    ToolOperator(
        name="memory_crud",
        supported_domains=frozenset({"user_preference"}),
        requires=frozenset(),
        provides=frozenset({"profile_updated"}),
        has_external_side_effect=True,
        cost_tier=0,
        source_key="memory_store",
    ),
    ToolOperator(
        name="hybrid_rag",
        supported_domains=frozenset({"paper_vault", "co_analysis", "cross_paper", "report_export"}),
        requires=frozenset(),
        provides=frozenset({"verified_synthesis"}),
        has_external_side_effect=False,
        cost_tier=1,
        source_key="hybrid_rag",
    ),
    ToolOperator(
        name="web_search",
        supported_domains=frozenset({"live_web", "paper_vault"}),
        requires=frozenset(),
        provides=frozenset({"web_evidence"}),
        has_external_side_effect=False,
        cost_tier=1,
        source_key="live_web",
    ),
    ToolOperator(
        name="co_analyze",
        supported_domains=frozenset({"co_analysis"}),
        requires=frozenset({"verified_synthesis"}),
        provides=frozenset({"panoramic_insights"}),
        has_external_side_effect=False,
        cost_tier=2,
        source_key="hybrid_rag",
    ),
    ToolOperator(
        name="compare_papers",
        supported_domains=frozenset({"cross_paper"}),
        requires=frozenset({"verified_synthesis"}),
        provides=frozenset({"cross_paper_matrix"}),
        has_external_side_effect=False,
        cost_tier=1,
        source_key="hybrid_rag",
    ),
    ToolOperator(
        name="calendar_read",
        supported_domains=frozenset({"personal_schedule"}),
        requires=frozenset(),
        provides=frozenset({"schedule_snapshot"}),
        has_external_side_effect=False,
        cost_tier=0,
        source_key="google_calendar",
    ),
    ToolOperator(
        name="calendar_write",
        supported_domains=frozenset({"personal_schedule"}),
        requires=frozenset(),
        provides=frozenset({"schedule_created"}),
        has_external_side_effect=True,
        cost_tier=1,
        source_key="google_calendar",
    ),
    ToolOperator(
        name="docx_export",
        supported_domains=frozenset({"report_export"}),
        requires=frozenset({"verified_synthesis"}),
        provides=frozenset({"docx_file"}),
        has_external_side_effect=True,
        cost_tier=1,
        source_key="filesystem",
    ),
)

_HEALTH_PRIORITY = {SourceHealth.FRESH: 0, SourceHealth.STALE: 1, SourceHealth.UNAVAILABLE: 2}


class ToolRegistry:
    """Bảng đăng ký và lập kế hoạch chọn công cụ xác định độ sâu <= 2."""

    def __init__(self, operators: Tuple[ToolOperator, ...] = DEFAULT_OPERATORS) -> None:
        self._operators: Dict[str, ToolOperator] = {op.name: op for op in operators}

    def get_operator(self, name: str) -> Optional[ToolOperator]:
        """Lấy định nghĩa ToolOperator theo tên."""
        return self._operators.get(name)

    def _is_allowed(self, op: ToolOperator, origin: RequestOrigin) -> bool:
        return not (op.has_external_side_effect and origin == "system")

    def _score_candidate(
        self, op: ToolOperator, health_map: Dict[str, SourceHealth]
    ) -> Tuple[int, int, str]:
        health = health_map.get(op.source_key, SourceHealth.FRESH)
        return (_HEALTH_PRIORITY.get(health, 1), op.cost_tier, op.name)

    def _find_provider(
        self,
        predicate: str,
        origin: RequestOrigin,
        health_map: Dict[str, SourceHealth],
    ) -> Optional[ToolOperator]:
        providers = [
            op
            for op in self._operators.values()
            if predicate in op.provides
            and not op.requires
            and self._is_allowed(op, origin)
            and health_map.get(op.source_key, SourceHealth.FRESH) != SourceHealth.UNAVAILABLE
        ]
        if not providers:
            return None
        providers.sort(key=lambda o: self._score_candidate(o, health_map))
        return providers[0]

    def _resolve_target_ops(
        self, domain: InfoDomain, origin: RequestOrigin, prefer_write: bool
    ) -> Tuple[List[ToolOperator], str]:
        domain_ops = [op for op in self._operators.values() if domain in op.supported_domains]
        if prefer_write:
            subset = [op for op in domain_ops if op.has_external_side_effect]
        else:
            subset = [op for op in domain_ops if not op.has_external_side_effect]
        filtered = subset or domain_ops
        allowed = [op for op in filtered if self._is_allowed(op, origin)]
        if filtered and not allowed:
            return [], f"User-Origin Invariant: origin='{origin}' bị chặn kích hoạt side-effect ở domain '{domain}'."
        return allowed, ""

    def _build_precondition_steps(
        self,
        target: ToolOperator,
        working_state: WorkingState,
        health: Dict[str, SourceHealth],
        max_depth: int,
    ) -> Tuple[List[PlanStep], str]:
        missing_reqs = target.requires - working_state.satisfied_predicates
        if not missing_reqs:
            return [], ""
        if max_depth < 2:
            return [], "Vượt ngưỡng độ sâu kế hoạch cho precondition."
        steps: List[PlanStep] = []
        for req in sorted(missing_reqs):
            prereq_op = self._find_provider(req, working_state.request_origin, health)
            if prereq_op is None:
                return [], f"Thiếu công cụ thỏa mãn precondition '{req}'."
            if len(steps) + 1 >= max_depth:
                return [], "Chuỗi precondition vượt quá 2 bước."
            steps.append(
                PlanStep(
                    operator_name=prereq_op.name,
                    reason=f"Thỏa mãn tiền đề '{req}' cho {target.name}",
                    cost_tier=prereq_op.cost_tier,
                    source_health=health.get(prereq_op.source_key, SourceHealth.FRESH),
                )
            )
        return steps, ""

    def plan(
        self,
        working_state: WorkingState,
        health_map: Optional[Dict[str, SourceHealth]] = None,
        prefer_write: bool = False,
        max_depth: int = 2,
    ) -> PlanTrace:
        """Lập chuỗi thực thi <= max_depth theo domain, origin invariant, freshness và cost_tier."""
        health = health_map or {}
        domain = working_state.goal_domain
        origin = working_state.request_origin

        allowed_ops, blocked = self._resolve_target_ops(domain, origin, prefer_write)
        if blocked:
            return PlanTrace(working_state.trace_id, domain, origin, (), blocked)

        available = [
            op for op in allowed_ops if health.get(op.source_key, SourceHealth.FRESH) != SourceHealth.UNAVAILABLE
        ]
        if not available:
            return PlanTrace(working_state.trace_id, domain, origin, (), f"Không có nguồn khả dụng cho '{domain}'.")

        available.sort(key=lambda o: self._score_candidate(o, health))
        target = available[0]
        steps, err = self._build_precondition_steps(target, working_state, health, max_depth)
        if err:
            return PlanTrace(working_state.trace_id, domain, origin, (), err)

        steps.append(
            PlanStep(
                operator_name=target.name,
                reason=f"Phục vụ trực tiếp domain '{domain}' (cost={target.cost_tier})",
                cost_tier=target.cost_tier,
                source_health=health.get(target.source_key, SourceHealth.FRESH),
            )
        )
        return PlanTrace(working_state.trace_id, domain, origin, tuple(steps[:max_depth]))
