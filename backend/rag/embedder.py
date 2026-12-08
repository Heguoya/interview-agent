"""
Embedder: text-to-vector via sentence-transformers or Ollama.
"""

from typing import List


class Embedder:
    def __init__(self, model_name: str = "BAAI/bge-small-zh-v1.5", device: str = "cpu",
                 use_ollama: bool = False, ollama_model: str = "bge-small"):
        self.model_name = model_name
        self.device = device
        self.use_ollama = use_ollama
        self.ollama_model = ollama_model
        self._model = None

    def _ensure_model(self):
        if self._model is not None:
            return
        if self.use_ollama:
            self._model = _OllamaEmbedding(self.ollama_model)
        else:
            self._model = _HuggingFaceEmbedding(self.model_name, self.device)

    def embed(self, texts: List[str]) -> List[List[float]]:
        self._ensure_model()
        return self._model.encode(texts)

    def embed_query(self, text: str) -> List[float]:
        self._ensure_model()
        return self._model.encode_query(text)

    @property
    def dimension(self) -> int:
        self._ensure_model()
        return self._model.dimension


class _HuggingFaceEmbedding:
    def __init__(self, model_name: str, device: str = "cpu"):
        from sentence_transformers import SentenceTransformer
        self.model = SentenceTransformer(model_name, device=device, local_files_only=True)
        self._dimension = self.model.get_embedding_dimension()

    @property
    def dimension(self) -> int:
        return self._dimension

    def encode(self, texts: List[str]) -> List[List[float]]:
        embeddings = self.model.encode(texts, normalize_embeddings=True,
                                       show_progress_bar=len(texts) > 100)
        return embeddings.tolist()

    def encode_query(self, text: str) -> List[float]:
        return self.model.encode([text], normalize_embeddings=True).tolist()[0]


class _OllamaEmbedding:
    def __init__(self, model_name: str = "bge-small"):
        import ollama
        self.client = ollama
        self.model_name = model_name
        self._dimension = self._detect_dimension()

    def _detect_dimension(self) -> int:
        try:
            test = self.client.embed(model=self.model_name, input="test")
            return len(test["embeddings"][0])
        except Exception:
            return 512

    @property
    def dimension(self) -> int:
        return self._dimension

    def encode(self, texts: List[str]) -> List[List[float]]:
        return [self.client.embed(model=self.model_name, input=t)["embeddings"][0] for t in texts]

    def encode_query(self, text: str) -> List[float]:
        return self.client.embed(model=self.model_name, input=text)["embeddings"][0]


def get_embedder(model_name: str = "BAAI/bge-small-zh-v1.5", device: str = "cpu",
                  use_ollama: bool = False) -> Embedder:
    return Embedder(model_name=model_name, device=device, use_ollama=use_ollama)
