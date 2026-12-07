"""
tools/benchmark_models.py — Pilot Benchmark độc lập (30 tác vụ × 3 model).
Không sửa config.py mặc định, không đụng pipeline production, không gửi dữ liệu
riêng tư (User_Profile.md / vault cá nhân) lên Cloud Free Tier.
"""
from __future__ import annotations

import json
import logging
import re
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.core.claim_extractor import _build_batch_prompt  # noqa: E402
from src.core.contracts.evidence import EvidenceSpan, make_evidence_id  # noqa: E402
from src.core.contracts.scientific import ClaimBatchOutput  # noqa: E402
from src.core.grounding import verify_and_build_span  # noqa: E402
from src.core.prompt_builder import PromptBuilder, PromptContext  # noqa: E402
from src.services.co_analyst import CoAnalystOutput  # noqa: E402

logger = logging.getLogger("BenchmarkModels")
EVAL_DIR = ROOT_DIR / "eval"
GEMINI_PAID_REF_IN = 0.30
GEMINI_PAID_REF_OUT = 2.50

_DEEP_TRACK_CASES: tuple[dict[str, Any], ...] = (
    {"id": "Q01", "papers": ["P001"], "trap": False, "expect": [["parent", "mở rộng", "parent-child"]]},
    {"id": "Q02", "papers": ["P001"], "trap": False, "expect": [["0.89"], ["0.78"]]},
    {"id": "Q03", "papers": ["P002"], "trap": False, "expect": [["legalqa"], ["5.2", "bm25"]]},
    {"id": "Q05", "papers": ["P003"], "trap": False, "expect": [["42%"]]},
    {"id": "Q06", "papers": ["P003", "P004"], "trap": False, "expect": [["4.1"], ["3.4"]]},
    {"id": "Q08", "papers": ["P005"], "trap": False, "expect": [["viết tắt", "đồng nghĩa", "canonical"]]},
    {"id": "Q09", "papers": ["P005"], "trap": False, "expect": [["91.0%", "91%"], ["0.14"]]},
    {"id": "Q11", "papers": ["P006"], "trap": False, "expect": [["3", "ba"]]},
    {"id": "Q12", "papers": ["P006"], "trap": False, "expect": [["96.8%"]]},
    {"id": "Q20", "papers": ["P001", "P002"], "trap": False, "expect": [["0.89"], ["0.64"]]},
    {
        "id": "T01",
        "query": "What exact BLEU score did HybridRAG achieve on WMT-24 German-English translation?",
        "papers": ["P001"],
        "trap": True,
        "expect": [],
    },
    {
        "id": "T02",
        "query": "Con số learning rate chính xác trong giai đoạn Phase 3 pretraining của ConceptHub là bao nhiêu?",
        "papers": ["P005"],
        "trap": True,
        "expect": [],
    },
)

_ABSTENTION_CUES = (
    "không có", "không đề cập", "không nêu", "không tìm thấy", "không chứa",
    "không rõ", "thiếu thông tin", "ngữ cảnh không", "not mentioned",
    "not provided", "no information", "does not mention", "not stated",
)


def _strip_json_fences(raw: str) -> str:
    txt = (raw or "").strip()
    m = re.search(r"```(?:json)?\s*([\s\S]*?)```", txt, flags=re.IGNORECASE)
    if m:
        return m.group(1).strip()
    return txt


def _load_eval_fixtures() -> tuple[Dict[str, Dict[str, Any]], Dict[str, Dict[str, Any]], Dict[str, Dict[str, Any]], List[Dict[str, Any]]]:
    papers: Dict[str, Dict[str, Any]] = {}
    for p in sorted((EVAL_DIR / "papers").glob("*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        papers[d["paper_id"]] = d

    questions = {
        row["question_id"]: row
        for row in (json.loads(line) for line in (EVAL_DIR / "questions.jsonl").read_text(encoding="utf-8").splitlines() if line.strip())
    }
    claims = {
        row["claim_id"]: row
        for row in (json.loads(line) for line in (EVAL_DIR / "gold_claims.jsonl").read_text(encoding="utf-8").splitlines() if line.strip())
    }
    conflicts = [
        json.loads(line) for line in (EVAL_DIR / "gold_conflicts.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()
    ]
    return papers, questions, claims, conflicts


def _build_tasks() -> List[Dict[str, Any]]:
    papers, questions, claims, conflicts = _load_eval_fixtures()
    tasks: List[Dict[str, Any]] = []
    tasks.extend(_build_deep_track_tasks(papers, questions))
    tasks.extend(_build_co_analyst_tasks(papers))
    tasks.extend(_build_claim_extraction_tasks(papers))
    tasks.extend(_build_conflict_tasks(claims, conflicts))
    return tasks


def _build_deep_track_tasks(papers: Dict[str, Dict[str, Any]], questions: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for spec in _DEEP_TRACK_CASES:
        qid = spec["id"]
        query = spec.get("query") or questions[qid]["query"]
        rag_parts: List[str] = []
        sources: List[str] = []
        for pid in spec["papers"]:
            pdata = papers[pid]
            sources.append(f"{pid}.json")
            for sec in pdata["sections"]:
                rag_parts.append(f"[{pid} | {sec['section']} | p.{sec['page']}] {sec['text']}")
        ctx = PromptContext(
            user_query=query,
            rag_context="\n".join(rag_parts),
            doc_sources=sources,
            cognitive_profile="",
        )
        sys_p, usr_p = PromptBuilder.build_answer(ctx, fast=False)
        out.append({
            "task_id": f"DT_{qid}",
            "group": "deep_track",
            "system_prompt": sys_p,
            "user_prompt": usr_p,
            "meta": {"trap": spec["trap"], "expect": spec["expect"], "query": query},
        })
    return out


def _build_co_analyst_tasks(papers: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for pid in ("P001", "P002", "P003", "P004", "P005"):
        pdata = papers[pid]
        spans: List[EvidenceSpan] = []
        for idx, sec in enumerate(pdata["sections"], start=1):
            txt = sec["text"]
            cid = f"{pid}_c{idx}"
            spans.append(EvidenceSpan(
                evidence_id=make_evidence_id(pid, "v1", cid, 0, len(txt)),
                paper_id=pid,
                document_version="v1",
                doc_path=f"eval/papers/{pid.lower()}.json",
                section_role="other",
                section_title=sec["section"],
                chunk_id=cid,
                child_chunk_ids=(),
                page=int(sec["page"]),
                start_offset=0,
                end_offset=len(txt),
                verbatim_quote=txt,
                grounding_method="exact",
                extraction_method="pymupdf_bbox",
            ))
        spans_ctx = "\n".join(f"[{sp.evidence_id} | {sp.section_title} | tr.{sp.page}] {sp.verbatim_quote}" for sp in spans)
        query = f"Đồng phân tích toàn cảnh bài báo {pid}: {pdata['title']}"
        sys_p, usr_p = PromptBuilder.build_co_analyst_prompt(query, spans_ctx, profile_text="")
        out.append({
            "task_id": f"CA_{pid}",
            "group": "co_analyst",
            "system_prompt": sys_p,
            "user_prompt": usr_p,
            "meta": {"valid_ids": sorted(sp.evidence_id for sp in spans)},
        })
    return out


def _build_claim_extraction_tasks(papers: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    batches = [
        ("CE_B1", ["P001", "P002"]),
        ("CE_B2", ["P003", "P004"]),
        ("CE_B3", ["P005"]),
        ("CE_B4", ["P006"]),
        ("CE_B5", ["P007", "P008"]),
    ]
    out: List[Dict[str, Any]] = []
    for tid, pids in batches:
        numbered: List[Tuple[str, Dict[str, Any]]] = []
        ref_lookup: Dict[str, Dict[str, Any]] = {}
        idx = 0
        for pid in pids:
            pdata = papers[pid]
            for sec in pdata["sections"]:
                if sec["section"].lower() in ("abstract", "tóm tắt") and len(pids) > 1:
                    continue
                ref = f"chunk_{idx}"
                idx += 1
                ch = {
                    "text": sec["text"],
                    "source": f"{pid}.json",
                    "page": int(sec["page"]),
                    "metadata": {"paper_id": pid, "section_title": sec["section"], "chunk_id": ref},
                }
                numbered.append((ref, ch))
                ref_lookup[ref] = ch
        out.append({
            "task_id": tid,
            "group": "claim_extraction",
            "system_prompt": "You extract grounded scientific claims. Output valid JSON only.",
            "user_prompt": _build_batch_prompt(numbered),
            "meta": {"ref_lookup": ref_lookup},
        })
    return out


def _build_conflict_tasks(claims: Dict[str, Dict[str, Any]], conflicts: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    sys_p = (
        "Bạn là bộ phân loại quan hệ lập luận khoa học.\n"
        "Phân loại cặp Claim A và Claim B vào ĐÚNG 1 trong 5 nhãn:\n"
        "- direct_contradiction: Cùng điều kiện, cùng chỉ số, cùng bài toán nhưng kết quả trái ngược trực tiếp.\n"
        "- condition_divergence: Khác tập dữ liệu, cấu hình, điều kiện thực nghiệm hoặc dạng đầu vào.\n"
        "- scope_divergence: Một claim giới hạn phạm vi ứng dụng/quy mô khác với claim còn lại.\n"
        "- supports: Hai claim bổ trợ/cùng chiều nhau.\n"
        "- undetermined: Thiếu điều kiện hoặc không đủ cơ sở để kết luận.\n"
        'Trả về JSON chuẩn: {"relation": "<nhãn>", "reason": "<ngắn gọn>"}.'
    )
    out: List[Dict[str, Any]] = []
    for pair in conflicts:
        ca = claims[pair["claim_a"]]
        cb = claims[pair["claim_b"]]
        usr_p = (
            f"Claim A ({ca['claim_id']} | {ca['paper_id']}): {ca['claim_text']}\n"
            f"  conditions={ca['conditions']} limitations={ca['limitations']} scope={ca['scope']}\n"
            f"  evidence={ca['evidence']['source_text']}\n\n"
            f"Claim B ({cb['claim_id']} | {cb['paper_id']}): {cb['claim_text']}\n"
            f"  conditions={cb['conditions']} limitations={cb['limitations']} scope={cb['scope']}\n"
            f"  evidence={cb['evidence']['source_text']}\n\n"
            "Phân loại JSON:"
        )
        out.append({
            "task_id": f"CF_{pair['pair_id']}",
            "group": "conflict_classification",
            "system_prompt": sys_p,
            "user_prompt": usr_p,
            "meta": {"gold_label": pair["label"]},
        })
    return out


def _fetch_openrouter_prices(or_key: str, model_ids: List[str]) -> Dict[str, Dict[str, Any]]:
    prices: Dict[str, Dict[str, Any]] = {m: {"price_status": "MISSING_PRICE"} for m in model_ids}
    req = urllib.request.Request("https://openrouter.ai/api/v1/models", headers={"Authorization": f"Bearer {or_key}"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            rows = json.loads(r.read().decode("utf-8")).get("data", [])
        by_id = {row["id"]: row for row in rows}
        for mid in model_ids:
            info = by_id.get(mid)
            if not info:
                continue
            pr = info.get("pricing") or {}
            if "prompt" in pr and "completion" in pr:
                prices[mid] = {
                    "price_status": "LIVE_OPENROUTER",
                    "prompt_per_m": float(pr["prompt"]) * 1e6,
                    "completion_per_m": float(pr["completion"]) * 1e6,
                }
    except Exception as exc:
        logger.warning("[Benchmark] Không lấy được bảng giá OpenRouter: %s", exc)
    return prices


def _call_openrouter_once(client: Any, model_id: str, sys_p: str, usr_p: str) -> Dict[str, Any]:
    t0 = time.perf_counter()
    ttft_ms: Optional[float] = None
    parts: List[str] = []
    usage_obj: Any = None
    finish_reason: Optional[str] = None
    actual_provider: Optional[str] = None
    has_reasoning = False

    stream = client.chat.completions.create(
        model=model_id,
        messages=[{"role": "system", "content": sys_p}, {"role": "user", "content": usr_p}],
        temperature=0.2,
        max_tokens=2048,
        stream=True,
        stream_options={"include_usage": True},
    )
    for chunk in stream:
        prov = getattr(chunk, "provider", None) or (getattr(chunk, "model_extra", None) or {}).get("provider")
        if prov:
            actual_provider = str(prov)
        if getattr(chunk, "usage", None) is not None:
            usage_obj = chunk.usage
        if getattr(chunk, "choices", None):
            ch = chunk.choices[0]
            if getattr(ch, "finish_reason", None):
                finish_reason = ch.finish_reason
            delta = getattr(ch, "delta", None)
            if delta is not None:
                if getattr(delta, "reasoning", None) or getattr(delta, "reasoning_content", None):
                    has_reasoning = True
                txt = getattr(delta, "content", None)
                if txt:
                    if ttft_ms is None:
                        ttft_ms = (time.perf_counter() - t0) * 1000
                    parts.append(txt)

    total_ms = (time.perf_counter() - t0) * 1000
    pt = getattr(usage_obj, "prompt_tokens", None) if usage_obj is not None else None
    ct = getattr(usage_obj, "completion_tokens", None) if usage_obj is not None else None
    details = getattr(usage_obj, "completion_tokens_details", None) if usage_obj is not None else None
    rt = getattr(details, "reasoning_tokens", None) if details is not None else None
    return {
        "raw_response": "".join(parts),
        "ttft_ms": round(ttft_ms, 2) if ttft_ms is not None else None,
        "total_ms": round(total_ms, 2),
        "prompt_tokens": pt,
        "completion_tokens": ct,
        "reasoning_tokens": rt,
        "has_reasoning": has_reasoning,
        "finish_reason": finish_reason or "missing",
        "actual_provider": actual_provider or "openrouter_unspecified",
    }


def _call_gemini_once(client: Any, genai_types: Any, model_id: str, sys_p: str, usr_p: str) -> Dict[str, Any]:
    t0 = time.perf_counter()
    ttft_ms: Optional[float] = None
    parts: List[str] = []
    usage_meta: Any = None
    finish_reason: Optional[str] = None

    stream = client.models.generate_content_stream(
        model=model_id,
        contents=usr_p,
        config=genai_types.GenerateContentConfig(
            system_instruction=sys_p,
            temperature=0.2,
            max_output_tokens=2048,
        ),
    )
    for chunk in stream:
        if getattr(chunk, "usage_metadata", None) is not None:
            usage_meta = chunk.usage_metadata
        if getattr(chunk, "candidates", None):
            fr = getattr(chunk.candidates[0], "finish_reason", None)
            if fr is not None:
                finish_reason = str(fr)
        txt = getattr(chunk, "text", None)
        if txt:
            if ttft_ms is None:
                ttft_ms = (time.perf_counter() - t0) * 1000
            parts.append(txt)

    total_ms = (time.perf_counter() - t0) * 1000
    pt = getattr(usage_meta, "prompt_token_count", None) if usage_meta is not None else None
    ct = getattr(usage_meta, "candidates_token_count", None) if usage_meta is not None else None
    rt = getattr(usage_meta, "thoughts_token_count", None) if usage_meta is not None else None
    return {
        "raw_response": "".join(parts),
        "ttft_ms": round(ttft_ms, 2) if ttft_ms is not None else None,
        "total_ms": round(total_ms, 2),
        "prompt_tokens": pt,
        "completion_tokens": ct,
        "reasoning_tokens": rt,
        "has_reasoning": bool(rt),
        "finish_reason": finish_reason or "missing",
        "actual_provider": "google_ai_studio",
    }


def _evaluate_response(task: Dict[str, Any], raw_text: str) -> Dict[str, Any]:
    grp = task["group"]
    meta = task["meta"]
    low = (raw_text or "").lower()
    if grp == "deep_track":
        if not raw_text.strip():
            return {"passed": False, "detail": "empty_response"}
        if meta["trap"]:
            abstained = any(cue in low for cue in _ABSTENTION_CUES)
            return {"passed": abstained, "abstained": abstained}
        hits = [any(opt.lower() in low for opt in group) for group in meta["expect"]]
        return {"passed": all(hits), "fact_recall": round(sum(hits) / max(1, len(hits)), 3)}

    clean = _strip_json_fences(raw_text)
    try:
        parsed_json = json.loads(clean)
    except Exception as exc:
        return {"json_valid": False, "schema_valid": False, "error": f"json_parse: {exc}"}

    if grp == "co_analyst":
        return _eval_co_analyst(parsed_json, set(meta["valid_ids"]))
    if grp == "claim_extraction":
        return _eval_claim_extraction(parsed_json, meta["ref_lookup"])
    return _eval_conflict(parsed_json, meta["gold_label"])


def _eval_co_analyst(parsed_json: Any, valid_ids: set[str]) -> Dict[str, Any]:
    try:
        obj = CoAnalystOutput.model_validate(parsed_json)
    except Exception as exc:
        return {"json_valid": True, "schema_valid": False, "error": f"pydantic: {exc}"}
    emitted = [g.evidence_id for g in obj.gems] + [c.evidence_id for c in obj.caveats]
    valid_cnt = sum(1 for eid in emitted if eid in valid_ids)
    rate = round(valid_cnt / len(emitted), 3) if emitted else 0.0
    passed = bool(obj.gems) and bool(obj.caveats) and bool(obj.follow_up_question.strip()) and rate == 1.0
    return {
        "json_valid": True,
        "schema_valid": True,
        "emitted_ids": len(emitted),
        "valid_ids": valid_cnt,
        "grounding_rate": rate,
        "passed": passed,
    }


def _eval_claim_extraction(parsed_json: Any, ref_lookup: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    data = {"claims": parsed_json} if isinstance(parsed_json, list) else parsed_json
    try:
        batch = ClaimBatchOutput.model_validate(data)
    except Exception as exc:
        return {"json_valid": True, "schema_valid": False, "error": f"pydantic: {exc}"}
    grounded = 0
    for item in batch.claims:
        ch = ref_lookup.get(item.chunk_ref)
        if ch is None:
            continue
        cmeta = ch["metadata"]
        span = verify_and_build_span(
            verbatim_quote=item.verbatim_evidence,
            parent_text=ch["text"],
            paper_id=cmeta["paper_id"],
            document_version="v1",
            doc_path=ch["source"],
            chunk_id=cmeta["chunk_id"],
            page=ch["page"],
            section_role="other",
            section_title=cmeta["section_title"],
            fuzzy_min=0.92,
        )
        if span is not None:
            grounded += 1
    total = len(batch.claims)
    rate = round(grounded / total, 3) if total else 0.0
    return {
        "json_valid": True,
        "schema_valid": True,
        "claims_emitted": total,
        "claims_grounded": grounded,
        "grounding_rate": rate,
        "passed": total > 0 and rate >= 0.8,
    }


def _eval_conflict(parsed_json: Any, gold_label: str) -> Dict[str, Any]:
    if not isinstance(parsed_json, dict) or "relation" not in parsed_json:
        return {"json_valid": True, "schema_valid": False, "passed": False}
    pred = str(parsed_json.get("relation", "")).strip().lower()
    false_contra = gold_label in ("condition_divergence", "scope_divergence") and pred == "direct_contradiction"
    return {
        "json_valid": True,
        "schema_valid": True,
        "predicted": pred,
        "gold": gold_label,
        "passed": pred == gold_label,
        "false_direct_contradiction": false_contra,
    }


def _compute_cost(call_res: Dict[str, Any], cfg: Dict[str, Any]) -> tuple[Optional[float], Optional[float], bool]:
    pt = call_res.get("prompt_tokens")
    ct = call_res.get("completion_tokens")
    if pt is None or ct is None:
        return None, None, True
    if cfg["pricing_tier"] == "google_ai_studio_free":
        ref = (pt * GEMINI_PAID_REF_IN + ct * GEMINI_PAID_REF_OUT) / 1e6
        return 0.0, round(ref, 6), False
    if cfg.get("price_status") != "LIVE_OPENROUTER":
        return None, None, False
    cost = (pt * cfg["prompt_per_m"] + ct * cfg["completion_per_m"]) / 1e6
    return round(cost, 6), None, False


def _run_model_task(cfg: Dict[str, Any], task: Dict[str, Any], or_client: Any, gm_client: Any, genai_types: Any) -> Dict[str, Any]:
    retries = 0
    err_msg = ""
    call_res: Optional[Dict[str, Any]] = None
    for attempt in range(2):
        try:
            if cfg["channel"] == "openrouter_paid":
                call_res = _call_openrouter_once(or_client, cfg["model_id"], task["system_prompt"], task["user_prompt"])
            else:
                call_res = _call_gemini_once(gm_client, genai_types, cfg["model_id"], task["system_prompt"], task["user_prompt"])
            break
        except Exception as exc:
            err_msg = str(exc)[:220]
            if attempt == 0 and any(code in err_msg for code in ("429", "503", "RESOURCE_EXHAUSTED", "timeout")):
                retries += 1
                time.sleep(2.5)
                continue
            break

    if call_res is None:
        return {
            "task_id": task["task_id"],
            "group": task["group"],
            "model_id": cfg["model_id"],
            "endpoint": cfg["endpoint"],
            "provider_channel": cfg["channel"],
            "actual_provider": "error",
            "pricing_tier": cfg["pricing_tier"],
            "retry_count": retries,
            "error": err_msg,
            "usage_missing": True,
            "cost_usd": None,
            "eval": {"passed": False},
            "raw_response": "",
        }

    cost_usd, paid_ref, usage_missing = _compute_cost(call_res, cfg)
    ct = call_res.get("completion_tokens")
    tok_s = round(ct / (call_res["total_ms"] / 1000.0), 2) if ct and call_res["total_ms"] > 0 else None
    eval_res = _evaluate_response(task, call_res["raw_response"])
    return {
        "task_id": task["task_id"],
        "group": task["group"],
        "model_id": cfg["model_id"],
        "endpoint": cfg["endpoint"],
        "provider_channel": cfg["channel"],
        "actual_provider": call_res["actual_provider"],
        "pricing_tier": cfg["pricing_tier"],
        "ttft_ms": call_res["ttft_ms"],
        "total_ms": call_res["total_ms"],
        "tokens_per_sec": tok_s,
        "prompt_tokens": call_res["prompt_tokens"],
        "completion_tokens": call_res["completion_tokens"],
        "reasoning_tokens": call_res["reasoning_tokens"],
        "has_reasoning": call_res["has_reasoning"],
        "finish_reason": call_res["finish_reason"],
        "usage_missing": usage_missing,
        "cost_usd": cost_usd,
        "paid_tier_ref_usd": paid_ref,
        "retry_count": retries,
        "error": "",
        "eval": eval_res,
        "raw_response": call_res["raw_response"],
    }


def _summarize_group(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    ok_rows = [r for r in rows if not r["error"]]
    passed = sum(1 for r in rows if r["eval"].get("passed"))
    costs = [r["cost_usd"] for r in ok_rows if r["cost_usd"] is not None]
    refs = [r["paid_tier_ref_usd"] for r in ok_rows if r.get("paid_tier_ref_usd") is not None]
    ttfts = [r["ttft_ms"] for r in ok_rows if r.get("ttft_ms") is not None]
    totals = [r["total_ms"] for r in ok_rows if r.get("total_ms") is not None]
    tok_ss = [r["tokens_per_sec"] for r in ok_rows if r.get("tokens_per_sec") is not None]
    json_rows = [r for r in ok_rows if "json_valid" in r["eval"]]
    schema_ok = sum(1 for r in json_rows if r["eval"].get("schema_valid"))
    gr_vals = [r["eval"]["grounding_rate"] for r in ok_rows if "grounding_rate" in r["eval"]]
    fc_vals = sum(1 for r in ok_rows if r["eval"].get("false_direct_contradiction"))
    return {
        "tasks": len(rows),
        "errors": len(rows) - len(ok_rows),
        "passed": passed,
        "pass_rate": round(passed / len(rows), 3) if rows else 0.0,
        "schema_valid": f"{schema_ok}/{len(json_rows)}" if json_rows else "n/a",
        "avg_grounding_rate": round(sum(gr_vals) / len(gr_vals), 3) if gr_vals else None,
        "false_contradiction_count": fc_vals,
        "usage_missing_count": sum(1 for r in ok_rows if r["usage_missing"]),
        "total_prompt_tokens": sum(r.get("prompt_tokens") or 0 for r in ok_rows),
        "total_completion_tokens": sum(r.get("completion_tokens") or 0 for r in ok_rows),
        "actual_cost_usd": round(sum(costs), 6) if len(costs) == len(ok_rows) and ok_rows else (round(sum(costs), 6) if costs else None),
        "paid_ref_usd": round(sum(refs), 6) if refs else None,
        "mean_ttft_ms": round(sum(ttfts) / len(ttfts), 1) if ttfts else None,
        "mean_total_ms": round(sum(totals) / len(totals), 1) if totals else None,
        "mean_tok_s": round(sum(tok_ss) / len(tok_ss), 1) if tok_ss else None,
    }


def _render_markdown(all_rows: List[Dict[str, Any]], configs: List[Dict[str, Any]]) -> str:
    lines = [
        "# Pilot Benchmark 3 Models — Digital Scholar V7.0-RC (30 tác vụ × 3 model)",
        "",
        "> **Lưu ý phạm vi:** Đây là **pilot benchmark** (30 tác vụ công khai trong `eval/`, không dùng `User_Profile.md` hay dữ liệu riêng tư), dùng kiểm định tất định + đối chiếu gold data (không dùng 1 LLM judge duy nhất).",
        "",
        "## 1. Cấu hình Endpoint, Provider & Pricing Tier",
        "",
        "| Model ID | Channel / Pricing Tier | Endpoint | Giá áp dụng (per 1M tok) |",
        "| :--- | :--- | :--- | :--- |",
    ]
    for c in configs:
        if c["pricing_tier"] == "google_ai_studio_free":
            pstr = f"`$0` billed (Free Tier) — ref Paid: `${GEMINI_PAID_REF_IN:.2f}/${GEMINI_PAID_REF_OUT:.2f}`"
        elif c.get("price_status") == "LIVE_OPENROUTER":
            pstr = f"`${c['prompt_per_m']:.3f} in / ${c['completion_per_m']:.3f} out`"
        else:
            pstr = "MISSING_PRICE"
        lines.append(f"| `{c['model_id']}` | `{c['pricing_tier']}` | `{c['endpoint']}` | {pstr} |")

    lines.extend(["", "## 2. Kết quả tách theo từng nhóm tác vụ", ""])
    groups = ("deep_track", "co_analyst", "claim_extraction", "conflict_classification")
    for grp in groups:
        lines.append(f"### Nhóm `{grp}`")
        lines.append("| Model | Pass | Errors | Schema Valid | Grounding | Cost USD (Billed / Ref) | Mean TTFT | Mean Total | Mean tok/s | Usage Missing |")
        lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
        for c in configs:
            sub = [r for r in all_rows if r["model_id"] == c["model_id"] and r["group"] == grp]
            st = _summarize_group(sub)
            gr = f"{st['avg_grounding_rate']:.3f}" if st["avg_grounding_rate"] is not None else "n/a"
            cost_s = f"`${st['actual_cost_usd']:.5f}`" if st["actual_cost_usd"] is not None else "MISSING"
            if st["paid_ref_usd"] is not None:
                cost_s += f" (ref `${st['paid_ref_usd']:.5f}`)"
            ttft_s = f"{st['mean_ttft_ms']}ms" if st["mean_ttft_ms"] is not None else "n/a"
            tot_s = f"{st['mean_total_ms']}ms" if st["mean_total_ms"] is not None else "n/a"
            tps_s = f"{st['mean_tok_s']}" if st["mean_tok_s"] is not None else "n/a"
            lines.append(
                f"| `{c['model_id']}` | {st['passed']}/{st['tasks']} ({st['pass_rate']*100:.0f}%) | "
                f"{st['errors']} | {st['schema_valid']} | {gr} | {cost_s} | {ttft_s} | {tot_s} | {tps_s} | {st['usage_missing_count']} |"
            )
        lines.append("")

    lines.append("## 3. Tổng hợp chi phí & token toàn phiên (30 tác vụ / model)")
    lines.append("| Model | Prompt Tokens | Completion Tokens | Billed Cost USD | Paid Ref USD | Missing Usage |")
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: |")
    for c in configs:
        sub = [r for r in all_rows if r["model_id"] == c["model_id"]]
        st = _summarize_group(sub)
        cost_s = f"`${st['actual_cost_usd']:.5f}`" if st["actual_cost_usd"] is not None else "MISSING"
        ref_s = f"`${st['paid_ref_usd']:.5f}`" if st["paid_ref_usd"] is not None else "-"
        lines.append(
            f"| `{c['model_id']}` | {st['total_prompt_tokens']} | {st['total_completion_tokens']} | {cost_s} | {ref_s} | {st['usage_missing_count']} |"
        )
    return "\n".join(lines) + "\n"


def run_benchmark() -> Dict[str, Any]:
    """Chạy pilot benchmark 30 tác vụ × 3 model và lưu JSON + Markdown summary."""
    import importlib
    import google.genai as genai
    from google.genai import types as genai_types
    from openai import OpenAI
    import src.shared.config as app_config

    importlib.reload(app_config)
    GEMINI_API_KEY = app_config.GEMINI_API_KEY
    OPENROUTER_API_KEY = app_config.OPENROUTER_API_KEY

    if not OPENROUTER_API_KEY or not GEMINI_API_KEY:
        raise RuntimeError("Cần cả OPENROUTER_API_KEY và GEMINI_API_KEY trong .env để chạy benchmark.")

    or_ids = ["openai/gpt-5.6-luna", "deepseek/deepseek-v4-pro"]
    or_prices = _fetch_openrouter_prices(OPENROUTER_API_KEY, or_ids)
    configs = [
        {"model_id": "openai/gpt-5.6-luna", "channel": "openrouter_paid", "endpoint": "https://openrouter.ai/api/v1", "pricing_tier": "openrouter_paid", **or_prices["openai/gpt-5.6-luna"]},
        {"model_id": "deepseek/deepseek-v4-pro", "channel": "openrouter_paid", "endpoint": "https://openrouter.ai/api/v1", "pricing_tier": "openrouter_paid", **or_prices["deepseek/deepseek-v4-pro"]},
        {"model_id": "gemini-2.5-flash", "channel": "google_ai_studio_free", "endpoint": "https://generativelanguage.googleapis.com", "pricing_tier": "google_ai_studio_free", "price_status": "FREE_TIER"},
    ]

    or_client = OpenAI(base_url="https://openrouter.ai/api/v1", api_key=OPENROUTER_API_KEY, timeout=45.0)
    gm_client = genai.Client(api_key=GEMINI_API_KEY, http_options=genai_types.HttpOptions(timeout=45000))
    tasks = _build_tasks()
    all_rows: List[Dict[str, Any]] = []

    for cfg in configs:
        logger.info("[Benchmark] Bắt đầu model=%s (%d tasks)...", cfg["model_id"], len(tasks))
        for idx, task in enumerate(tasks, start=1):
            row = _run_model_task(cfg, task, or_client, gm_client, genai_types)
            all_rows.append(row)
            logger.info("  [%s] %s (%d/%d) passed=%s err=%s", cfg["model_id"], task["task_id"], idx, len(tasks), row["eval"].get("passed"), row["error"] or "none")
            if cfg["channel"] == "google_ai_studio_free":
                time.sleep(0.6)

    out_json = EVAL_DIR / "benchmark_models_results.json"
    out_md = EVAL_DIR / "benchmark_models_summary.md"
    payload = {"tasks_count": len(tasks), "configs": configs, "results": all_rows}
    out_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    out_md.write_text(_render_markdown(all_rows, configs), encoding="utf-8")
    return {"tasks": len(tasks), "calls": len(all_rows), "json_path": str(out_json), "md_path": str(out_md)}


if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv()
    logging.getLogger().setLevel(logging.INFO)
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("[%(asctime)s] %(message)s", datefmt="%H:%M:%S"))
    logging.getLogger().addHandler(handler)
    summary = run_benchmark()
    print(json.dumps(summary, ensure_ascii=False))
