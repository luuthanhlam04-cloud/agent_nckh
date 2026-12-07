"""
src/core/interfaces.py — Domain Ports (ABCs) cho kiến trúc Ports & Adapters.
"""
from abc import ABC, abstractmethod
from typing import Any, Dict, Generator, List, Optional


class IKnowledgeStore(ABC):
    """Interface cho vector/graph knowledge stores."""

    @abstractmethod
    def search(self, query: str, top_k: int) -> List[Dict[str, Any]]:
        pass

    @abstractmethod
    def upsert_chunks(self, chunks: List[Dict[str, Any]]) -> List[str]:
        pass

    @abstractmethod
    def close(self) -> None:
        pass


class IEmbedding(ABC):
    """Interface cho các mô hình nhúng (Embedding Models)."""

    @property
    @abstractmethod
    def dimension(self) -> int:
        pass

    @property
    @abstractmethod
    def model_name(self) -> str:
        pass

    @abstractmethod
    def embed_query(self, text: str) -> List[float]:
        pass

    @abstractmethod
    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        pass

    @abstractmethod
    def warmup(self) -> None:
        """Khởi động model/session để không bị tính vào latency."""
        pass


class IRetriever(ABC):
    """Interface cho retrieval strategies (HybridRAGRetriever, NCKHRetriever)."""

    @abstractmethod
    def retrieve(self, query: str, top_k: int = 5) -> List[Dict[str, Any]]:
        pass


class ILLMClient(ABC):
    """Interface cho LLM providers (GeminiLLMClient, OpenRouterLLMClient, Failover)."""

    @abstractmethod
    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        **kwargs: Any,
    ) -> Generator[str, None, None]:
        pass


class IParser(ABC):
    """Interface cho document parsers (PDFParser, PPTXParser, FormatCascade)."""

    @abstractmethod
    def parse(self, file_path: str) -> List[Dict[str, Any]]:
        pass

    @abstractmethod
    def supported_extensions(self) -> List[str]:
        pass


class IReranker(ABC):
    """Interface cho các mô hình Reranker (Voyage, Gemini, CrossEncoder)."""

    @abstractmethod
    def rerank(
        self, query: str, chunks: List[Dict[str, Any]], top_k: int
    ) -> List[Dict[str, Any]]:
        """Trả về list chunks đã sort lại theo relevance."""
        pass

    @abstractmethod
    def warmup(self) -> None:
        """Khởi động Reranker."""
        pass


class IMemoryStore(ABC):
    """Interface cho memory persistence layer (SQLiteMemoryStore, v.v.)."""

    @abstractmethod
    def save_daily_summary(self, date_str: str, content: str) -> None:
        pass

    @abstractmethod
    def save_quick_note(self, content: str) -> None:
        pass

    @abstractmethod
    def save_memory(self, memory_type: str, content: str) -> None:
        pass

    @abstractmethod
    def get_recent_summaries(self, n: int = 7) -> List[Dict[str, Any]]:
        pass

    @abstractmethod
    def get_recent_notes(self, n: int = 20) -> List[Dict[str, Any]]:
        pass

    @abstractmethod
    def log_retrieval(
        self,
        query: str,
        config_meta: Dict[str, Any],
        chunks: List[Dict[str, Any]],
        latency_ms: float,
    ) -> None:
        pass

    def upsert_trait(self, trait: Any) -> Any:
        """Thêm hoặc cập nhật một CognitiveTrait."""
        raise NotImplementedError

    def get_traits(self, status: Optional[str] = None) -> List[Any]:
        """Lấy danh sách CognitiveTrait theo trạng thái."""
        return []

    def mark_tombstone(self, memory_id: str) -> bool:
        """Xóa mềm một CognitiveTrait sang trạng thái tombstone."""
        raise NotImplementedError

    def promote_pending_trait(self, memory_id: str, statement: Optional[str] = None) -> bool:
        """Thăng cấp một trait từ pending_review lên active/manual."""
        raise NotImplementedError

    @abstractmethod
    def close(self) -> None:
        pass


class ISTTProvider(ABC):
    """Interface cho Speech-to-Text providers (GeminiLiveSTT, GeminiSTT)."""

    @abstractmethod
    def start(self) -> None:
        pass

    @abstractmethod
    def push(self, chunk: bytes) -> None:
        pass

    @abstractmethod
    def stop(self) -> None:
        pass

    @abstractmethod
    def get_transcript(self) -> str:
        pass


class ITTSProvider(ABC):
    """Interface cho Text-to-Speech providers (EdgeTTSProvider, VieNeuONNXTTSProvider)."""

    @property
    @abstractmethod
    def provider_name(self) -> str:
        pass

    @abstractmethod
    def is_available(self) -> bool:
        """Kiểm tra provider đã sẵn sàng tổng hợp âm thanh chưa."""
        pass

    @abstractmethod
    def synthesize(
        self,
        text: str,
        output_path: Optional[str] = None,
        voice: Optional[str] = None,
        rate: Optional[str] = None,
        pitch: Optional[str] = None,
    ) -> Optional[str]:
        """Tổng hợp văn bản thành file âm thanh và trả về đường dẫn."""
        pass
