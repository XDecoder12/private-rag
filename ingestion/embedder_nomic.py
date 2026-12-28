
import requests


OLLAMA_URL = "http://localhost:11434"
EMBEDDING_MODEL = "nomic-embed-text"
VECTOR_SIZE = 768


class Embedder:

    def __init__(self):
        self.url = f"{OLLAMA_URL}/api/embed"
        self.model = EMBEDDING_MODEL

    def embed_texts(self, texts: list[str]) -> list[list[float]]:

        if not texts:
            return []

        response = requests.post(
            self.url,
            json={
                "model": self.model,
                "input": texts
            },
            timeout=120
        )

        response.raise_for_status()

        embeddings = response.json()["embeddings"]

        if len(embeddings) != len(texts):
            raise ValueError(
                "Number of embeddings does not match number of input texts."
            )

        for embedding in embeddings:
            if len(embedding) != VECTOR_SIZE:
                raise ValueError(
                    f"Expected {VECTOR_SIZE} dimensions, "
                    f"received {len(embedding)}."
                )

        return embeddings

    def embed_query(self, query: str) -> list[float]:

        return self.embed_texts([query])[0]
