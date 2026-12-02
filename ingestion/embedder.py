
import requests


OLLAMA_URL = "http://localhost:11434"
EMBEDDING_MODEL = "nomic-embed-text"


class Embedder:

    def __init__(self):
        self.url = f"{OLLAMA_URL}/api/embed"
        self.model = EMBEDDING_MODEL

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """
        Generate embeddings for multiple text chunks.
        """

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
                "Number of embeddings does not match number of texts."
            )

        for embedding in embeddings:
            if len(embedding) != 768:
                raise ValueError(
                    "Unexpected embedding dimension."
                )

        return embeddings

    def embed_query(self, query: str) -> list[float]:
        """
        Generate an embedding for a single employee question.
        """

        embeddings = self.embed_texts([query])

        return embeddings[0]


if __name__ == "__main__":

    embedder = Embedder()

    sample_texts = [
        "ONGC equipment maintenance procedures.",
        "Safety guidelines for industrial equipment."
    ]

    vectors = embedder.embed_texts(sample_texts)

    print("Embedding generation successful!")
    print("Number of vectors:", len(vectors))
    print("Vector dimensions:", len(vectors[0]))

    query_vector = embedder.embed_query(
        "How should industrial equipment be maintained?"
    )

    print("Query vector dimensions:", len(query_vector))
