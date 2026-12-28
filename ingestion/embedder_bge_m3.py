from ingestion.embedder_qwen3 import Embedder as OllamaEmbedder

EMBEDDING_MODEL = "bge-m3"


class Embedder(OllamaEmbedder):
    def __init__(self):
        super().__init__()
        self.model = EMBEDDING_MODEL
