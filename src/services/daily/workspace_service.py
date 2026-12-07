"""
src/services/daily/workspace_service.py — Google Calendar integration với Idempotency Ledger.
"""
import hashlib
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Optional, Tuple
from zoneinfo import ZoneInfo

import google.genai as genai
from googleapiclient.discovery import build
from pydantic import BaseModel, Field

from src.core.interfaces import IMemoryStore
from src.core.prompt_builder import PromptBuilder
from src.services.daily.google_auth import get_google_credentials
from src.shared.config import FAST_LLM_MODEL, GEMINI_API_KEY

logger = logging.getLogger("WorkspaceService")


class CalendarEventSchema(BaseModel):
    title: str = Field(description="Tiêu đề sự kiện")
    date_iso: str = Field(description="Ngày YYYY-MM-DD (để trống nếu không rõ)")
    time_iso: str = Field(description="Giờ HH:MM:SS (để trống nếu không rõ)")
    duration_minutes: int = Field(default=60, description="Thời lượng (phút)")


def _extract_event_info(user_text: str) -> CalendarEventSchema:
    if not GEMINI_API_KEY or "điền" in GEMINI_API_KEY.lower():
        raise ValueError("Chưa cấu hình GEMINI_API_KEY.")
    client = genai.Client(api_key=GEMINI_API_KEY)
    now = datetime.now()
    today_str = f"{now.strftime('%Y-%m-%d %H:%M:%S')} (Thứ {now.weekday() + 2})"
    prompt = PromptBuilder.build_calendar_extract_prompt(user_text, today_str)
    response = client.models.generate_content(
        model=FAST_LLM_MODEL,
        contents=prompt,
        config=genai.types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=CalendarEventSchema,
            temperature=0.0,
        ),
    )
    try:
        return CalendarEventSchema(**json.loads(response.text))
    except Exception as e:
        logger.error("[WorkspaceService] Lỗi parse JSON từ LLM: %s", e)
        return CalendarEventSchema(title=user_text, date_iso="", time_iso="")


def _get_calendar_service() -> Any:
    return build("calendar", "v3", credentials=get_google_credentials())


def get_calendar_events(user_text: str = "") -> str:
    """Đọc danh sách sự kiện sắp tới từ Google Calendar."""
    try:
        service = _get_calendar_service()
        now_utc = datetime.utcnow().isoformat() + "Z"
        events = (
            service.events()
            .list(
                calendarId="primary",
                timeMin=now_utc,
                maxResults=5,
                singleEvents=True,
                orderBy="startTime",
            )
            .execute()
            .get("items", [])
        )
        if not events:
            return "Bạn không có lịch trình nào sắp tới."
        lines = ["Lịch trình sắp tới của bạn:"]
        for event in events:
            start = event["start"].get("dateTime", event["start"].get("date"))
            try:
                dt = datetime.fromisoformat(start.replace("Z", "+00:00"))
                time_str = dt.strftime("%d/%m lúc %H:%M")
            except ValueError:
                time_str = str(start)
            lines.append(f"- {time_str}: {event.get('summary', '')}")
        return "\n".join(lines)
    except Exception as e:
        logger.error("[WorkspaceService] Lỗi Calendar API: %s", e)
        return f"Không thể lấy lịch: {e}"


def _make_calendar_dedup_key(title: str, date_iso: str, time_iso: str) -> str:
    raw = f"cal:{title.strip().lower()}|{date_iso.strip()}|{time_iso.strip()}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:20]


def _get_hcm_tz() -> Any:
    try:
        return ZoneInfo("Asia/Ho_Chi_Minh")
    except Exception:
        return timezone(timedelta(hours=7))


def _same_start_minute(raw_event_start: str, target_dt: datetime) -> bool:
    if not raw_event_start:
        return True
    try:
        parsed_ev = datetime.fromisoformat(raw_event_start.replace("Z", "+00:00"))
        if parsed_ev.tzinfo is not None and target_dt.tzinfo is not None:
            return abs((parsed_ev - target_dt).total_seconds()) <= 300
        return parsed_ev.strftime("%Y-%m-%dT%H:%M") == target_dt.strftime("%Y-%m-%dT%H:%M")
    except ValueError:
        return False


def _reconcile_orphan_pending(
    service: Any, parsed: CalendarEventSchema, start_dt: datetime, dedup_key: str = ""
) -> Tuple[str, Optional[str]]:
    """
    Đối soát bản ghi PENDING mồ côi không dùng fuzzy title:
      1) Khớp exact privateExtendedProperty ds_dedup_key nếu API hỗ trợ.
      2) Khớp exact normalized title + thời gian bắt đầu (±5 phút).
      3) Nếu có >1 ứng viên trùng khớp → trả ("AMBIGUOUS", None) để đánh dấu NEEDS_REVIEW.
    """
    events_api = service.events()
    if dedup_key:
        try:
            exact_key_items = (
                events_api.list(
                    calendarId="primary",
                    privateExtendedProperty=f"ds_dedup_key={dedup_key}",
                    singleEvents=True,
                )
                .execute()
                .get("items", [])
            )
            if len(exact_key_items) == 1:
                return "MATCH", str(exact_key_items[0].get("id", "reconciled_event"))
            if len(exact_key_items) > 1:
                return "AMBIGUOUS", None
        except TypeError as exc:
            logger.debug("[WorkspaceService] privateExtendedProperty không hỗ trợ: %s", exc)

    tz = _get_hcm_tz()
    aware_start = start_dt if start_dt.tzinfo else start_dt.replace(tzinfo=tz)
    win_start = (aware_start - timedelta(minutes=5)).isoformat()
    win_end = (aware_start + timedelta(minutes=5)).isoformat()
    existing = (
        events_api.list(calendarId="primary", timeMin=win_start, timeMax=win_end, singleEvents=True)
        .execute()
        .get("items", [])
    )
    target_title = parsed.title.strip().lower()
    matches = [
        ev
        for ev in existing
        if ev.get("summary", "").strip().lower() == target_title
        and _same_start_minute(ev.get("start", {}).get("dateTime", ""), aware_start)
    ]
    if len(matches) == 1:
        return "MATCH", str(matches[0].get("id", "reconciled_event"))
    if len(matches) > 1:
        return "AMBIGUOUS", None
    return "NONE", None


def _is_definite_pre_insert_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return isinstance(exc, ValueError) or any(code in msg for code in ("400", "401", "403", "404", "invalid"))


def create_calendar_event(
    user_text: str,
    memory_store: Optional[IMemoryStore] = None,
    request_origin: str = "user_text",
    extractor_fn: Optional[Callable[[str], CalendarEventSchema]] = None,
    service_factory: Optional[Callable[[], Any]] = None,
) -> str:
    """Tạo sự kiện Google Calendar kèm Idempotency Ledger & đối soát exact/extendedProperty."""
    if request_origin == "system":
        return "[BLOCKED] Không cho phép tiến trình hệ thống tự động tạo lịch Google Calendar."

    dedup_key = ""
    try:
        parsed = (extractor_fn or _extract_event_info)(user_text)
        if not parsed.date_iso or not parsed.time_iso:
            return (
                f"Tôi hiểu bạn muốn tạo lịch '{parsed.title}'. "
                "Nhưng bạn chưa cung cấp ngày hoặc giờ cụ thể. Hãy nói lại chi tiết hơn nhé!"
            )

        tz = _get_hcm_tz()
        start_dt = datetime.fromisoformat(f"{parsed.date_iso}T{parsed.time_iso}").replace(tzinfo=tz)
        end_dt = start_dt + timedelta(minutes=parsed.duration_minutes)
        dedup_key = _make_calendar_dedup_key(parsed.title, parsed.date_iso, parsed.time_iso)
        service = (service_factory or _get_calendar_service)()

        if memory_store is not None and hasattr(memory_store, "get_side_effect"):
            rec = memory_store.get_side_effect(dedup_key)
            if rec is not None and rec.status == "COMPLETED":
                return (
                    f"Lịch '{parsed.title}' lúc {parsed.time_iso} ngày {parsed.date_iso} "
                    f"đã được tạo trước đó (id={rec.external_id})."
                )
            if rec is not None and rec.status in ("PENDING", "NEEDS_REVIEW"):
                status_tag, existing_id = _reconcile_orphan_pending(service, parsed, start_dt, dedup_key=dedup_key)
                if status_tag == "MATCH" and existing_id:
                    memory_store.record_side_effect_completed(dedup_key, existing_id)
                    return (
                        f"Đã đối soát lịch '{parsed.title}' tồn tại sẵn trên Calendar "
                        f"(id={existing_id}), bỏ qua tạo trùng."
                    )
                if status_tag == "AMBIGUOUS":
                    if hasattr(memory_store, "record_side_effect_status"):
                        memory_store.record_side_effect_status(dedup_key, "NEEDS_REVIEW")
                    return (
                        f"[NEEDS_REVIEW] Tìm thấy nhiều sự kiện trùng tên/giờ cho '{parsed.title}', "
                        "không tự động tạo trùng hay chốt COMPLETED."
                    )

        if memory_store is not None and hasattr(memory_store, "record_side_effect_pending"):
            memory_store.record_side_effect_pending(dedup_key, "calendar_write", parsed.model_dump())

        event_body = {
            "summary": parsed.title,
            "start": {"dateTime": start_dt.isoformat(), "timeZone": "Asia/Ho_Chi_Minh"},
            "end": {"dateTime": end_dt.isoformat(), "timeZone": "Asia/Ho_Chi_Minh"},
            "extendedProperties": {"private": {"ds_dedup_key": dedup_key}},
            "reminders": {"useDefault": False, "overrides": [{"method": "popup", "minutes": 30}]},
        }
        event = service.events().insert(calendarId="primary", body=event_body).execute()
        if memory_store is not None and hasattr(memory_store, "record_side_effect_completed"):
            memory_store.record_side_effect_completed(dedup_key, str(event.get("id", "")))

        return (
            f"Đã tạo lịch '{parsed.title}' vào lúc {parsed.time_iso} ngày {parsed.date_iso}. "
            "Điện thoại của bạn sẽ đổ chuông nhắc trước 30 phút."
        )
    except Exception as e:
        if dedup_key and memory_store is not None and _is_definite_pre_insert_error(e):
            if hasattr(memory_store, "record_side_effect_status"):
                memory_store.record_side_effect_status(dedup_key, "FAILED")
        logger.error("[WorkspaceService] Lỗi tạo lịch: %s", e)
        return f"Lỗi tạo sự kiện: {e}"
