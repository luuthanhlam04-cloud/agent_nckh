"""
src/services/canvas_exporter.py — Xuất bản đồ đối chiếu đa bài báo ra định dạng Obsidian `.canvas` JSON.
"""
import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List

_EDGE_COLORS = {
    "supports": "4",              # Xanh lá (ủng hộ)
    "condition_divergence": "3",  # Vàng (khác điều kiện thực nghiệm)
    "direct_contradiction": "1",  # Đỏ (mâu thuẫn trực tiếp)
    "undetermined": "6",          # Tím nhạt (chưa đủ điều kiện)
}


def _safe_slug(topic: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", (topic or "comparison").strip()).strip("_")[:60] or "comparison"


class CanvasExporter:
    """Sinh file JSON chuẩn Obsidian Canvas cho đối chiếu ScientificClaim đa bài báo."""

    def __init__(self, vault_path: str) -> None:
        self.canvas_dir = Path(vault_path) / "05_Research_Journal" / "Canvases"
        self.canvas_dir.mkdir(parents=True, exist_ok=True)

    def export_comparison_canvas(
        self,
        topic: str,
        papers: List[Dict[str, Any]],
        comparisons: List[Dict[str, Any]],
    ) -> Path:
        """Tạo sơ đồ `.canvas` gồm các node bài báo và cạnh quan hệ có điều kiện."""
        nodes: List[Dict[str, Any]] = []
        paper_node_ids: Dict[str, str] = {}

        for idx, paper in enumerate(papers):
            pid = paper.get("paper_id", f"paper_{idx}")
            nid = f"node_{idx}_{_safe_slug(pid)}"
            paper_node_ids[pid] = nid
            col = idx % 3
            row = idx // 3
            title = paper.get("title", pid)
            summary = paper.get("summary", "")
            nodes.append(
                {
                    "id": nid,
                    "type": "text",
                    "x": col * 420,
                    "y": row * 280,
                    "width": 360,
                    "height": 220,
                    "text": f"### {title}\n`{pid}`\n\n{summary}".strip(),
                }
            )

        edges: List[Dict[str, Any]] = []
        for idx, cmp_item in enumerate(comparisons):
            src_id = paper_node_ids.get(cmp_item.get("paper_a", ""))
            dst_id = paper_node_ids.get(cmp_item.get("paper_b", ""))
            if not src_id or not dst_id:
                continue
            rel = cmp_item.get("relation", "undetermined")
            edges.append(
                {
                    "id": f"edge_{idx}",
                    "fromNode": src_id,
                    "fromSide": "right",
                    "toNode": dst_id,
                    "toSide": "left",
                    "color": _EDGE_COLORS.get(rel, "6"),
                    "label": f"{rel}: {cmp_item.get('reason', '')}"[:80],
                }
            )

        canvas_data = {"nodes": nodes, "edges": edges}
        out_path = self.canvas_dir / f"{_safe_slug(topic)}.canvas"
        tmp_path = out_path.with_name(f".{out_path.name}.tmp")
        tmp_path.write_text(json.dumps(canvas_data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(str(tmp_path), str(out_path))
        return out_path
