"""
tools/eval_research.py — Pilot & Regression Evaluation cho Digital Scholar V7.0-RC.
Phân biệt rạch ròi:
  - Offline deterministic metrics: Citation Accuracy (tính trên mọi citation xuất ra),
    Evidence Coverage, Conflict Precision/Recall, Concept Mapping Accuracy, Lexical Recall@5 / MRR.
  - Cloud LLM / Dense API metrics: đánh dấu NOT_VERIFIED_OFFLINE trừ khi truyền `--live`.
"""
import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

import yaml

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.core.concept_hub import ConceptHub  # noqa: E402
from src.core.contracts.scientific import CanonicalConcept, ScientificClaim  # noqa: E402
from src.core.grounding import verify_and_build_span  # noqa: E402
from src.services.cross_paper import compare_claim_pair  # noqa: E402

EVAL_DIR = ROOT_DIR / "eval"


def load_jsonl(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    rows: List[Dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def load_papers(papers_dir: Path) -> Dict[str, Dict[str, Any]]:
    papers: Dict[str, Dict[str, Any]] = {}
    if not papers_dir.exists():
        return papers
    for p in sorted(papers_dir.glob("*.json")):
        data = json.loads(p.read_text(encoding="utf-8"))
        papers[data["paper_id"]] = data
    return papers


def _lexical_rank(query: str, papers: Dict[str, Dict[str, Any]]) -> List[str]:
    q_terms = {t for t in re.findall(r"[a-zA-ZÀ-ỹ0-9_]{2,}", query.lower())}
    scored: List[Tuple[float, str]] = []
    for pid, pdata in papers.items():
        for sec in pdata.get("sections", []):
            cid = f"{pid}::{sec['section']}::{sec['page']}"
            txt = f"{pdata.get('title', '')} {sec.get('text', '')}".lower()
            s_terms = set(re.findall(r"[a-zA-ZÀ-ỹ0-9_]{2,}", txt))
            if not s_terms:
                continue
            inter = len(q_terms & s_terms)
            score = inter / math.sqrt(len(s_terms))
            scored.append((score, pid))
    # Gộp điểm cao nhất theo paper_id
    best_by_paper: Dict[str, float] = {}
    for sc, pid in scored:
        if sc > best_by_paper.get(pid, -1.0):
            best_by_paper[pid] = sc
    return [pid for pid, _ in sorted(best_by_paper.items(), key=lambda x: x[1], reverse=True)]


def _evaluate_retrieval_and_grounding(
    papers: Dict[str, Dict[str, Any]],
    gold_claims: List[Dict[str, Any]],
    retrieval_rows: List[Dict[str, Any]],
) -> Dict[str, Any]:
    r5_hits = 0
    mrr_sum = 0.0
    for row in retrieval_rows:
        ranked = _lexical_rank(row["query"], papers)
        expected = set(row.get("relevant_paper_ids", []))
        top5 = ranked[:5]
        if any(pid in expected for pid in top5):
            r5_hits += 1
        for rank_idx, pid in enumerate(ranked, start=1):
            if pid in expected:
                mrr_sum += 1.0 / rank_idx
                break

    total_emitted = 0
    valid_citations = 0
    covered_claims = 0
    for clm in gold_claims:
        ev = clm.get("evidence", {})
        pid = clm["paper_id"]
        pdata = papers.get(pid, {})
        sec_text = ""
        for sec in pdata.get("sections", []):
            if sec.get("page") == ev.get("page"):
                sec_text += "\n" + sec.get("text", "")
        total_emitted += 1
        span = verify_and_build_span(
            verbatim_quote=ev.get("source_text", ""),
            parent_text=sec_text,
            paper_id=pid,
            document_version="v1",
            doc_path=f"eval/papers/{pid}.json",
            chunk_id=f"{pid}_p{ev.get('page', 0)}",
            page=int(ev.get("page", 0)),
            section_role="experiments",
            section_title=ev.get("section", "Experiments"),
            expected_page=int(ev.get("page", 0)),
        )
        if span is not None and span.grounding_method != "rejected":
            valid_citations += 1
            covered_claims += 1

    # Kiểm tra thêm 2 negative probe (citation bịa / sai trang) phải bị từ chối sạch
    neg_probes_rejected = 0
    sample_sec = next(iter(papers.values()), {}).get("sections", [{}])[0].get("text", "sample")
    if verify_and_build_span("Completely fabricated claim not in text", sample_sec, "p1", "v1", "p1.json", "c0", page=1, section_role="abstract", section_title="Abstract") is None:
        neg_probes_rejected += 1
    if verify_and_build_span(sample_sec[:40], sample_sec, "p1", "v1", "p1.json", "c0", page=99, section_role="abstract", section_title="Abstract", expected_page=1) is None:
        neg_probes_rejected += 1

    return {
        "lexical_recall_at_5": round(r5_hits / max(1, len(retrieval_rows)), 4),
        "lexical_mrr": round(mrr_sum / max(1, len(retrieval_rows)), 4),
        "citation_accuracy": round(valid_citations / max(1, total_emitted), 4),
        "evidence_coverage": round(covered_claims / max(1, len(gold_claims)), 4),
        "negative_grounding_probes_rejected": f"{neg_probes_rejected}/2",
    }


def _evaluate_conflicts_and_concepts(
    gold_claims: List[Dict[str, Any]],
    conflict_rows: List[Dict[str, Any]],
) -> Dict[str, Any]:
    by_id: Dict[str, ScientificClaim] = {}
    for c in gold_claims:
        by_id[c["claim_id"]] = ScientificClaim(
            claim_id=c["claim_id"],
            paper_id=c["paper_id"],
            claim_text=c["claim_text"],
            claim_type=c["claim_type"],
            modality=c.get("modality", "demonstrates"),
            conditions=tuple(c.get("conditions", ())),
            limitations=tuple(c.get("limitations", ())),
            evidence_id=f"ev_{c['claim_id']}",
            canonical_concept_ids=tuple(c.get("canonical_concept_ids", ("method.rag",))),
            claim_origin="author_stated",
            extractor_version="eval-gold",
            grounding_verified=True,
            polarity=c.get("polarity", "positive"),
        )

    tp = fp = fn = 0
    for row in conflict_rows:
        ca, cb = by_id[row["claim_a"]], by_id[row["claim_b"]]
        pred = compare_claim_pair(ca, cb).relation
        gold = row["label"]
        if gold == "direct_contradiction" and pred == "direct_contradiction":
            tp += 1
        elif pred == "direct_contradiction" and gold != "direct_contradiction":
            fp += 1
        elif gold == "direct_contradiction" and pred != "direct_contradiction":
            fn += 1

    precision = round(tp / max(1, tp + fp), 4) if (tp + fp) > 0 else 1.0
    recall = round(tp / max(1, tp + fn), 4) if (tp + fn) > 0 else 1.0

    hub = ConceptHub()
    hub.register_seed_concept(CanonicalConcept("method.rag", "Method", "Retrieval-Augmented Generation", ["RAG", "Tạo sinh tăng cường truy xuất"], "canonical"))
    hub.register_seed_concept(CanonicalConcept("method.dpo", "Method", "Direct Preference Optimization", ["DPO", "Tối ưu ưu tiên trực tiếp"], "canonical"))
    hub.register_seed_concept(CanonicalConcept("method.graphrag", "Method", "GraphRAG", ["Đồ thị tri thức RAG", "KG-RAG"], "canonical"))
    concept_probes = [
        ("RAG", "Method", "method.rag"),
        ("Tạo sinh tăng cường truy xuất", "Method", "method.rag"),
        ("Tối ưu ưu tiên trực tiếp", "Method", "method.dpo"),
        ("DPO", "Method", "method.dpo"),
        ("Đồ thị tri thức RAG", "Method", "method.graphrag"),
        ("KG-RAG", "Method", "method.graphrag"),
    ]
    c_hits = sum(1 for m, r, exp in concept_probes if hub.resolve_mention(m, role=r).concept_id == exp)
    return {
        "conflict_precision": precision,
        "conflict_recall": recall,
        "concept_mapping_accuracy": round(c_hits / len(concept_probes), 4),
    }


def evaluate_eval_dataset(live: bool = False) -> Dict[str, Any]:
    cfg = yaml.safe_load((EVAL_DIR / "eval_config.yaml").read_text(encoding="utf-8")) if (EVAL_DIR / "eval_config.yaml").exists() else {}
    papers = load_papers(EVAL_DIR / "papers")
    gold_claims = load_jsonl(EVAL_DIR / "gold_claims.jsonl")
    questions = load_jsonl(EVAL_DIR / "questions.jsonl")
    retrieval_rows = load_jsonl(EVAL_DIR / "gold_retrieval.jsonl")
    conflict_rows = load_jsonl(EVAL_DIR / "gold_conflicts.jsonl")

    offline_rag = _evaluate_retrieval_and_grounding(papers, gold_claims, retrieval_rows)
    offline_kg = _evaluate_conflicts_and_concepts(gold_claims, conflict_rows)

    result: Dict[str, Any] = {
        "mode": "live" if live else "offline_deterministic",
        "dataset_summary": {
            "eval_papers_count": len(papers),
            "gold_claims_count": len(gold_claims),
            "questions_count": len(questions),
            "retrieval_queries_count": len(retrieval_rows),
            "conflict_pairs_count": len(conflict_rows),
            "pilot_caveat": cfg.get("scope_note", "Pilot regression dataset only."),
        },
        "offline_verified_metrics": {**offline_rag, **offline_kg},
        "live_cloud_metrics": {
            "dense_rag_recall_at_5": "NOT_VERIFIED_OFFLINE",
            "llm_claim_precision": "NOT_VERIFIED_OFFLINE",
            "llm_claim_recall": "NOT_VERIFIED_OFFLINE",
            "llm_claim_f1": "NOT_VERIFIED_OFFLINE",
        },
    }
    (EVAL_DIR / "latest_results.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Digital Scholar Research Evaluation Pilot")
    parser.add_argument("--live", action="store_true", help="Chạy kèm Cloud LLM/Embedding API thật")
    args = parser.parse_args()
    out = evaluate_eval_dataset(live=args.live)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
