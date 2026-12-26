"""Embedding model factory - turns text into vectors that capture meaning."""
from functools import cached_property, lru_cache
from pathlib import Path

from langchain_core.embeddings import Embeddings


def _load_model():
    """ChromaDB's MiniLM, tuned for a small server that embeds one text at a time.

    ChromaDB pads every text to 256 tokens and uses every core it can see, which
    on shared hosting are not ours. Without that the vectors are the same, for
    about a tenth of the CPU time.
    """
    # Imported here because it is slow, and the chatbot can answer without it.
    from chromadb.utils.embedding_functions import ONNXMiniLM_L6_V2

    class LightMiniLM(ONNXMiniLM_L6_V2):
        @cached_property
        def tokenizer(self):
            tokenizer = super().tokenizer
            tokenizer.no_padding()
            return tokenizer

        @cached_property
        def model(self):
            options = self.ort.SessionOptions()
            options.intra_op_num_threads = 1
            path = Path(self.DOWNLOAD_PATH, self.EXTRACTED_FOLDER_NAME, "model.onnx")
            return self.ort.InferenceSession(
                str(path), options, providers=["CPUExecutionProvider"]
            )

    return LightMiniLM()


class MiniLMEmbeddings(Embeddings):
    """all-MiniLM-L6-v2 on ONNX Runtime: 384-dim, local and free.

    ONNX Runtime ships with ChromaDB, so this needs no PyTorch.
    """

    def __init__(self) -> None:
        self._embed = _load_model()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self.embed_query(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed([text])[0].tolist()


@lru_cache  # load the model once (it's expensive to initialize)
def get_embeddings() -> MiniLMEmbeddings:
    return MiniLMEmbeddings()
