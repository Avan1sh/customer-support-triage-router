"""Embedding model factory - turns text into vectors that capture meaning."""
from functools import lru_cache

from chromadb.utils.embedding_functions import ONNXMiniLM_L6_V2
from langchain_core.embeddings import Embeddings


class MiniLMEmbeddings(Embeddings):
    """all-MiniLM-L6-v2 on ONNX Runtime: 384-dim, local and free.

    ONNX Runtime ships with ChromaDB, so this needs no PyTorch. It is the same
    model as the sentence-transformers build, so existing vectors stay valid.
    """

    def __init__(self) -> None:
        self._embed = ONNXMiniLM_L6_V2(preferred_providers=["CPUExecutionProvider"])

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [vector.tolist() for vector in self._embed(texts)] if texts else []

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text])[0]


@lru_cache  # load the model once (it's expensive to initialize)
def get_embeddings() -> MiniLMEmbeddings:
    return MiniLMEmbeddings()
