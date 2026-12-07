"""
docx_exporter.py — Xuất Báo Cáo Học Thuật ra Word (.docx) theo cơ chế ghi nguyên tử `.tmp.docx -> os.replace()`.
"""
import gc
import logging
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Optional, Tuple

logger = logging.getLogger("DocxExporter")

_DESKTOP = os.path.join(os.path.expanduser("~"), "Desktop")
_INVALID_CHARS = re.compile(r'[\\/:*?"<>|]')


def _sanitize_filename(name: str) -> str:
    cleaned = _INVALID_CHARS.sub("_", name)
    return cleaned[:60].strip()


class DocxExporter:
    """Xuất báo cáo học thuật ra file Word từ Orchestrator (ghi nguyên tử qua file tạm)."""

    def __init__(self, orchestrator: Any) -> None:
        self._orchestrator = orchestrator
        logger.info("[DocxExporter] Khởi tạo.")

    def export(
        self,
        topic: str,
        output_dir: Optional[str] = None,
    ) -> Tuple[str, str]:
        """Thực thi pipeline xuất báo cáo Word và trả về (output_path, status_message)."""
        if not topic or not topic.strip():
            return "", "Chủ đề báo cáo không được de trống."

        topic = topic.strip()
        try:
            gen = self._orchestrator.run(
                user_input=(
                    f"Hãy viết một bài báo cáo học thuật đầy đủ về chủ đề: {topic}. "
                    "Bao gồm: định nghĩa, phương pháp, ứng dụng, hạn chế và hướng phát triển."
                )
            )
            rag_content = "".join(chunk for chunk in gen if chunk)
            sources = self._orchestrator.get_last_sources() if hasattr(self._orchestrator, "get_last_sources") else []
        except Exception as e:
            logger.error("[DocxExporter] Lỗi RAG: %s", e, exc_info=True)
            return "", f"Lỗi truy xuất tri thức: {str(e)[:80]}"

        output_path = self._build_docx(topic, rag_content, sources, output_dir=output_dir)
        gc.collect()
        if not output_path:
            return "", "Lỗi tạo file Word. Kiểm tra python-docx đã cài."

        filename = Path(output_path).name
        return output_path, f"Đã kết xuất báo cáo '{topic}' thành công. Tên file: {filename}"

    def _populate_header_and_sources(self, doc: Any, topic: str, content: str, sources: list) -> None:
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.shared import Pt, RGBColor

        title_para = doc.add_paragraph()
        title_run = title_para.add_run(f"Báo Cáo Học Thuật: {topic}")
        title_run.font.name = "Times New Roman"
        title_run.font.size = Pt(16)
        title_run.font.bold = True
        title_run.font.color.rgb = RGBColor(0x1A, 0x1A, 0x6C)
        title_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        self._set_east_asian_font(title_run, "Times New Roman")

        meta_para = doc.add_paragraph()
        meta_run = meta_para.add_run(
            f"Ngày tạo: {datetime.now().strftime('%d/%m/%Y %H:%M')}  |  Digital Scholar"
        )
        meta_run.font.name = "Times New Roman"
        meta_run.font.size = Pt(10)
        meta_run.font.italic = True
        meta_run.font.color.rgb = RGBColor(0x80, 0x80, 0x80)
        meta_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        self._set_east_asian_font(meta_run, "Times New Roman")

        self._add_horizontal_rule(doc)
        doc.add_heading("Nội Dung Báo Cáo", level=1)
        self._add_content_paragraphs(doc, content)

        if sources:
            doc.add_heading("Tài Liệu Tham Khảo", level=1)
            for src in sources[:10]:
                ref_para = doc.add_paragraph(style="List Number")
                ref_run = ref_para.add_run(str(src)[:200])
                ref_run.font.name = "Times New Roman"
                ref_run.font.size = Pt(11)
                self._set_east_asian_font(ref_run, "Times New Roman")

    def _save_doc_atomic(self, doc: Any, output_path: str) -> str:
        tmp_path = f"{output_path}.tmp.docx"
        try:
            doc.save(tmp_path)
            try:
                os.replace(tmp_path, output_path)
                return output_path
            except PermissionError:
                stem, ext = os.path.splitext(output_path)
                alt_path = f"{stem}_{datetime.now().strftime('%H%M%S')}{ext}"
                logger.warning("[DocxExporter] File đích đang bị khóa -> lưu sang %s", alt_path)
                os.replace(tmp_path, alt_path)
                return alt_path
        finally:
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass

    def _build_docx(
        self,
        topic: str,
        content: str,
        sources: list,
        output_dir: Optional[str] = None,
    ) -> Optional[str]:
        """Xây dựng file `.docx` (A4, lề 2.5cm) và lưu nguyên tử qua `.tmp.docx`."""
        try:
            from docx import Document
            from docx.shared import Cm

            doc = Document()
            sec = doc.sections[0]
            sec.page_height, sec.page_width = Cm(29.7), Cm(21.0)
            sec.left_margin = sec.right_margin = sec.top_margin = sec.bottom_margin = Cm(2.5)

            self._populate_header_and_sources(doc, topic, content, sources)

            target_dir = output_dir or _DESKTOP
            Path(target_dir).mkdir(parents=True, exist_ok=True)
            filename = f"BaoCao_{_sanitize_filename(topic)}_{datetime.now().strftime('%Y%m%d_%H%M')}.docx"
            output_path = os.path.join(target_dir, filename)
            return self._save_doc_atomic(doc, output_path)
        except ImportError:
            logger.error("[DocxExporter] python-docx chưa cài.")
            return None
        except Exception as e:
            logger.error("[DocxExporter] Lỗi tạo docx: %s", e, exc_info=True)
            return None

    def _add_content_paragraphs(self, doc: Any, content: str) -> None:
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.shared import Pt

        for line in content.strip().split("\n"):
            line = line.rstrip()
            if not line:
                doc.add_paragraph()
                continue
            if line.startswith("### "):
                self._format_heading(doc.add_heading(line[4:], level=3), Pt(12))
            elif line.startswith("## "):
                self._format_heading(doc.add_heading(line[3:], level=2), Pt(13))
            elif line.startswith("# "):
                self._format_heading(doc.add_heading(line[2:], level=1), Pt(14))
            elif line.startswith(("- ", "* ")):
                run = doc.add_paragraph(style="List Bullet").add_run(line[2:])
                run.font.name, run.font.size = "Times New Roman", Pt(12)
                self._set_east_asian_font(run, "Times New Roman")
            elif len(line) > 2 and line[0].isdigit() and line[1] in ".)":
                run = doc.add_paragraph(style="List Number").add_run(line[2:].strip())
                run.font.name, run.font.size = "Times New Roman", Pt(12)
                self._set_east_asian_font(run, "Times New Roman")
            else:
                p = doc.add_paragraph()
                p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
                parts = line.split("**") if "**" in line else [line]
                for idx, part in enumerate(parts):
                    if not part:
                        continue
                    r = p.add_run(part)
                    r.font.name, r.font.size = "Times New Roman", Pt(12)
                    r.font.bold = "**" in line and (idx % 2 == 1)
                    self._set_east_asian_font(r, "Times New Roman")

    def _format_heading(self, heading_para: Any, font_size: Any) -> None:
        for run in heading_para.runs:
            run.font.name = "Times New Roman"
            run.font.size = font_size
            self._set_east_asian_font(run, "Times New Roman")

    @staticmethod
    def _set_east_asian_font(run: Any, font_name: str) -> None:
        try:
            from docx.oxml import OxmlElement
            from docx.oxml.ns import qn

            r_pr = run._r.get_or_add_rPr()
            r_fonts = r_pr.find(qn("w:rFonts"))
            if r_fonts is None:
                r_fonts = OxmlElement("w:rFonts")
                r_pr.insert(0, r_fonts)
            for attr in ("ascii", "hAnsi", "cs", "eastAsia"):
                r_fonts.set(qn(f"w:{attr}"), font_name)
        except Exception as e:
            logger.debug("[DocxExporter] Set east asian font: %s", e)

    @staticmethod
    def _add_horizontal_rule(doc: Any) -> None:
        try:
            from docx.oxml import OxmlElement
            from docx.oxml.ns import qn

            p = doc.add_paragraph()
            p_bdr = OxmlElement("w:pBdr")
            bottom = OxmlElement("w:bottom")
            bottom.set(qn("w:val"), "single")
            bottom.set(qn("w:sz"), "6")
            bottom.set(qn("w:space"), "1")
            bottom.set(qn("w:color"), "1A1A6C")
            p_bdr.append(bottom)
            p._p.get_or_add_pPr().append(p_bdr)
        except Exception as e:
            logger.debug("[DocxExporter] Horizontal rule: %s", e)
