import logging
import os
from typing import Optional

import yaml
from pydantic import BaseModel

logger = logging.getLogger("RAGConfig")


class EmbeddingConfig(BaseModel):
    provider: str = "gemini"


class RerankerConfig(BaseModel):
    enabled: bool = True
    provider: str = "voyage"


class RetrievalConfig(BaseModel):
    wide_factor: int = 4
    top_k: int = 5


class ContextConfig(BaseModel):
    max_chunk_tokens: int = 20000
    prompt_version: str = "v2"


class ParseGateConfig(BaseModel):
    min_clean_ratio: float = 0.90
    require_sections: bool = True
    header_footer_repeat_ratio: float = 0.60


class ClaimsConfig(BaseModel):
    batch_size: int = 5
    fuzzy_min: float = 0.92
    m5_min_score: int = 1
    extractor_version: str = "m6-v1"


class ConceptHubConfig(BaseModel):
    link_min: float = 0.90
    emergent_max: float = 0.78


class CoAnalystConfig(BaseModel):
    max_tokens: int = 8000
    local_ratio: float = 0.60
    global_ratio: float = 0.40


class RAGConfig(BaseModel):
    dev_mode: bool = False
    embedding: EmbeddingConfig = EmbeddingConfig()
    reranker: RerankerConfig = RerankerConfig()
    retrieval: RetrievalConfig = RetrievalConfig()
    context: ContextConfig = ContextConfig()
    parse_gate: ParseGateConfig = ParseGateConfig()
    claims: ClaimsConfig = ClaimsConfig()
    concept_hub: ConceptHubConfig = ConceptHubConfig()
    co_analyst: CoAnalystConfig = CoAnalystConfig()


_config_instance: Optional[RAGConfig] = None


def get_rag_config() -> RAGConfig:
    """Đọc và cache cấu hình từ config/rag.yaml."""
    global _config_instance
    if _config_instance is not None:
        return _config_instance

    base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    config_path = os.path.join(base_dir, "config", "rag.yaml")

    if not os.path.exists(config_path):
        logger.warning("[RAGConfig] File %s không tồn tại. Sử dụng default config.", config_path)
        _config_instance = RAGConfig()
        return _config_instance

    try:
        with open(config_path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        _config_instance = RAGConfig(**data)
        logger.info("[RAGConfig] Loaded config từ %s", config_path)
    except Exception as e:
        logger.error("[RAGConfig] Lỗi khi load config: %s. Sử dụng default config.", e)
        _config_instance = RAGConfig()

    return _config_instance
