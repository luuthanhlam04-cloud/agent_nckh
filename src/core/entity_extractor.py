"""
src/core/entity_extractor.py — Adapter trích xuất thực thể tuân thủ A006 (chỉ nhận ILLMClient qua DI).
"""
import json
import logging
from typing import Any, Dict, List, Optional, Tuple

from src.core.interfaces import ILLMClient

logger = logging.getLogger("EntityExtractor")


class GeminiEntityExtractor:
    """Trích xuất Entity và Relationship từ văn bản thông qua ILLMClient được tiêm."""

    def __init__(self, llm_client: Optional[ILLMClient] = None) -> None:
        self.llm_client: Optional[ILLMClient] = llm_client
        self.prompt_template = (
            "Bạn là một chuyên gia phân tích dữ liệu nghiên cứu khoa học.\n"
            "Hãy đọc đoạn văn bản sau và trích xuất các thực thể (Entities) và mối quan hệ (Relationships) quan trọng.\n"
            "Trả về ĐÚNG định dạng JSON sau, không có markdown thừa:\n"
            '{"entities": [{"id": "tên_thực_thể", "label": "LOẠI_THỰC_THỂ"}], '
            '"relationships": [{"source": "tên_1", "target": "tên_2", "type": "LOẠI_QUAN_HỆ"}]}\n\n'
            "Văn bản:\n{text}"
        )

    def extract(
        self, chunks: List[Dict[str, Any]]
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """Trích xuất danh sách (entities, relationships) từ các chunks."""
        if self.llm_client is None:
            logger.warning("[EntityExtractor] Chưa inject ILLMClient — bỏ qua trích xuất.")
            return [], []

        all_entities: List[Dict[str, Any]] = []
        all_relationships: List[Dict[str, Any]] = []
        logger.info("[EntityExtractor] Bắt đầu trích xuất entities từ %d chunks...", len(chunks))

        for chunk in chunks:
            text = chunk.get("text", "")
            if not text or len(text) < 50:
                continue

            prompt = self.prompt_template.replace("{text}", text)
            try:
                response_gen = self.llm_client.generate(
                    system_prompt="", user_prompt=prompt, temperature=0.1
                )
                clean = "".join(list(response_gen)).strip()
                if clean.startswith("```json"):
                    clean = clean[7:-3].strip()
                elif clean.startswith("```"):
                    clean = clean[3:-3].strip()
                data = json.loads(clean)
                all_entities.extend(data.get("entities", []))
                all_relationships.extend(data.get("relationships", []))
            except Exception as e:
                logger.error("[EntityExtractor] Lỗi trích xuất từ chunk: %s", e)

        unique_entities = list(
            {e["id"]: e for e in all_entities if isinstance(e, dict) and "id" in e and "label" in e}.values()
        )
        logger.info(
            "[EntityExtractor] Trích xuất %d entities và %d relationships.",
            len(unique_entities),
            len(all_relationships),
        )
        return unique_entities, all_relationships
