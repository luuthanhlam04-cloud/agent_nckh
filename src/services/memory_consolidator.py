"""
memory_consolidator.py — Trí nhớ Ngầm định Ban đêm & Gating Đúc kết Hồ sơ Tư duy.
"""
import gc
import hashlib
import json
import logging
import os
import re
from datetime import date, timedelta
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from src.core.contracts.memory import CognitiveTrait, TraitBlock
from src.core.interfaces import IMemoryStore
from src.core.prompt_builder import PromptBuilder

logger = logging.getLogger("MemoryConsolidator")

_STATE_FILE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
    ".consolidation_state",
)
_CORE_BLOCKS: frozenset[str] = frozenset(
    {"thinking_style", "collaboration_attitude", "research_taste"}
)


class _TraitProposalItem(BaseModel):
    block: str = "active_insight"
    statement: str = ""


class _TraitProposalBatch(BaseModel):
    proposals: List[_TraitProposalItem] = Field(default_factory=list)


def _topic_keywords(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-zA-ZÀ-ỹ0-9_]{3,}", (text or "").lower())}


def _has_independent_context(existing_contexts: List[str], new_context: str) -> bool:
    """Chống nhầm việc nhắc lại cùng 1 nguồn/chủ đề ở 2 ngày thành 2 bằng chứng độc lập."""
    if not new_context.strip() or not existing_contexts:
        return True
    new_kw = _topic_keywords(new_context)
    if not new_kw:
        return True
    for old_ctx in existing_contexts:
        old_kw = _topic_keywords(old_ctx)
        if not old_kw:
            continue
        union = new_kw | old_kw
        jaccard = len(new_kw & old_kw) / len(union)
        if jaccard >= 0.75:
            return False
    return True


class MemoryConsolidator:
    """Quản lý hội tụ trí nhớ dài hạn và đề xuất CognitiveTrait có kiểm soát."""

    def __init__(
        self,
        memory: Any,
        memory_store: IMemoryStore,
        gemini_api_key: str = "",
        profile_sync: Any = None,
    ) -> None:
        self._memory = memory
        self._store = memory_store
        self._api_key = gemini_api_key
        self._profile_sync = profile_sync
        self._scheduler = None
        logger.info("[MemoryConsolidator] Khởi tạo với IMemoryStore.")

    def _load_state(self) -> dict:
        try:
            if os.path.exists(_STATE_FILE):
                with open(_STATE_FILE, "r", encoding="utf-8") as f:
                    return json.load(f)
        except Exception as e:
            logger.warning("[MemoryConsolidator] Không đọc được state: %s", e)
        return {"last_consolidated_date": None}

    def _save_state(self, consolidated_date: date) -> None:
        tmp_path = f"{_STATE_FILE}.tmp"
        try:
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump({"last_consolidated_date": consolidated_date.isoformat()}, f)
            os.replace(tmp_path, _STATE_FILE)
        except Exception as e:
            logger.error("[MemoryConsolidator] Không lưu được state: %s", e)

    def check_and_catchup(self) -> None:
        """Kiểm tra khi khởi động: chạy bù nếu bỏ lỡ ngày consolidate trước đó."""
        last_str = self._load_state().get("last_consolidated_date")
        if last_str is None:
            return
        try:
            last_date = date.fromisoformat(last_str)
        except ValueError:
            return
        if last_date < date.today():
            self.run_consolidation(is_catchup=True)

    def propose_traits(
        self,
        proposals: List[Dict[str, str]],
        session_day: Optional[str] = None,
        topic_context: str = "",
    ) -> List[CognitiveTrait]:
        """
        Áp dụng luật Gating cho các đề xuất đặc điểm tư duy:
          - `manual`: BẤT KHẢ XÂM PHẠM (không ghi đè).
          - `tombstone`: KHÔNG bao giờ tự ý hồi sinh.
          - 3 khối cốt lõi -> luôn `pending_review`.
          - `active_insight`: cần >= 2 ngày lịch VÀ ngữ cảnh quan sát độc lập mới chuyển `active`.
        """
        day_str = session_day or date.today().isoformat()
        existing_all = self._store.get_traits()
        by_id = {t.memory_id: t for t in existing_all}
        by_stmt = {t.statement.strip().lower(): t for t in existing_all}
        saved: List[CognitiveTrait] = []

        for item in proposals:
            block: TraitBlock = item.get("block", "active_insight")  # type: ignore[assignment]
            stmt = (item.get("statement") or "").strip()
            if not stmt:
                continue
            mid = item.get("memory_id") or f"mem_{hashlib.sha1(f'{block}:{stmt}'.encode('utf-8')).hexdigest()[:8]}"
            prev = by_id.get(mid) or by_stmt.get(stmt.lower())

            if prev is not None:
                if prev.source == "manual" or prev.status == "tombstone":
                    continue
                days = sorted(set([*prev.distinct_session_ids, day_str]))
                contexts = list(prev.topic_contexts)
                indep_ok = _has_independent_context(contexts, topic_context)
                if topic_context.strip() and topic_context.strip() not in contexts:
                    contexts.append(topic_context.strip()[:160])

                can_promote = block not in _CORE_BLOCKS and len(days) >= 2 and indep_ok
                next_status = "active" if can_promote else "pending_review"
                expires = (date.fromisoformat(day_str) + timedelta(days=30)).isoformat() if block == "active_insight" else prev.expires_at
                updated = CognitiveTrait(
                    memory_id=prev.memory_id,
                    block=prev.block,
                    statement=prev.statement,
                    source="distilled",
                    version=prev.version,
                    distinct_session_ids=days,
                    status=next_status,  # type: ignore[arg-type]
                    expires_at=expires,
                    synced_to_md=prev.synced_to_md,
                    topic_contexts=contexts,
                )
                saved.append(self._store.upsert_trait(updated))
                continue

            days = [day_str]
            contexts = [topic_context.strip()[:160]] if topic_context.strip() else []
            expires = (date.fromisoformat(day_str) + timedelta(days=30)).isoformat() if block == "active_insight" else None
            trait = CognitiveTrait(
                memory_id=mid,
                block=block,
                statement=stmt,
                source="distilled",
                version=1,
                distinct_session_ids=days,
                status="pending_review",
                expires_at=expires,
                synced_to_md=False,
                topic_contexts=contexts,
            )
            saved.append(self._store.upsert_trait(trait))
        return saved

    def _extract_trait_proposals(self, raw_log: str) -> List[Dict[str, str]]:
        """Trích xuất ứng viên CognitiveTrait từ nhật ký hội thoại (có JSON Schema gating)."""
        if not self._api_key or not raw_log.strip():
            return []
        try:
            import google.genai as genai
            import google.genai.types as genai_types

            system_instruction, user_prompt = PromptBuilder.build_trait_extract_prompt(raw_log)
            client = genai.Client(api_key=self._api_key)
            resp = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=user_prompt,
                config=genai_types.GenerateContentConfig(
                    system_instruction=system_instruction,
                    response_mime_type="application/json",
                    response_schema=_TraitProposalBatch,
                    temperature=0.1,
                    max_output_tokens=512,
                ),
            )
            batch = _TraitProposalBatch.model_validate(json.loads(resp.text))
            return [{"block": p.block, "statement": p.statement} for p in batch.proposals if p.statement.strip()]
        except Exception as exc:
            logger.warning("[MemoryConsolidator] Trait proposal extraction fallback: %s", exc)
            return []

    def run_consolidation(self, is_catchup: bool = False) -> None:
        """Đồng bộ User_Profile -> Reduce ngày -> Gọi propose_traits() -> Sync lại ra Markdown."""
        if self._profile_sync is not None:
            try:
                self._profile_sync.sync()
            except Exception as e:
                logger.warning("[MemoryConsolidator] ProfileSync trước consolidate lỗi: %s", e)

        if not self._memory or len(self._memory) == 0:
            self._store.save_daily_summary(date.today().isoformat(), "Không có nội dung học thuật trong ngày.")
            self._save_state(date.today())
            return

        raw_log = self._memory.get_context_string()
        summary = self._reduce_with_gemini(raw_log)
        self._store.save_daily_summary(date.today().isoformat(), summary)

        proposals = self._extract_trait_proposals(raw_log)
        if proposals:
            self.propose_traits(proposals, topic_context=summary[:160])
            if self._profile_sync is not None:
                try:
                    self._profile_sync.sync()
                except Exception as exc:
                    logger.warning("[MemoryConsolidator] ProfileSync sau propose_traits lỗi: %s", exc)

        gc.collect()
        self._save_state(date.today())

    def _reduce_with_gemini(self, raw_log: str) -> str:
        if not self._api_key:
            return f"[Raw log - thiếu API key]\n\n{raw_log}"
        try:
            import google.genai as genai
            import google.genai.types as genai_types

            system_instruction, user_prompt = PromptBuilder.build_daily_reduce_prompt(raw_log)
            client = genai.Client(api_key=self._api_key)
            response = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=user_prompt,
                config=genai_types.GenerateContentConfig(
                    system_instruction=system_instruction,
                    temperature=0.3,
                    max_output_tokens=1024,
                ),
            )
            return response.text.strip()
        except Exception as e:
            logger.error("[MemoryConsolidator] Lỗi Gemini Flash: %s", e, exc_info=True)
            return f"[Hội tụ thất bại: {str(e)[:100]}]\n\n{raw_log}"

    def start_scheduler(self) -> None:
        """Khởi động APScheduler BackgroundScheduler lúc 0:00 hằng đêm."""
        try:
            from apscheduler.schedulers.background import BackgroundScheduler
            from apscheduler.triggers.cron import CronTrigger

            self._scheduler = BackgroundScheduler(
                job_defaults={"misfire_grace_time": 3600}, timezone="Asia/Ho_Chi_Minh"
            )
            self._scheduler.add_job(
                func=self.run_consolidation,
                trigger=CronTrigger(hour=0, minute=0),
                id="nightly_memory_consolidation",
                replace_existing=True,
            )
            self._scheduler.start()
        except Exception as e:
            logger.warning("[MemoryConsolidator] Scheduler disabled: %s", e)

    def stop_scheduler(self) -> None:
        """Dừng scheduler khi thoát ứng dụng."""
        if self._scheduler and self._scheduler.running:
            try:
                self._scheduler.shutdown(wait=False)
            except Exception as e:
                logger.error("[MemoryConsolidator] Lỗi dừng scheduler: %s", e)
