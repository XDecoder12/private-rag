
from langchain_ollama import OllamaEmbeddings
from langchain_core.embeddings import Embeddings
from pydantic import PrivateAttr


# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

OLLAMA_URL = "http://localhost:11434"

EMBEDDING_MODEL = "nomic-embed-text:latest"

VECTOR_SIZE = 768

DOCUMENT_PREFIX = "search_document: "
QUERY_PREFIX = "search_query: "


# --------------------------------------------------
# NOMIC LANGCHAIN EMBEDDER
# --------------------------------------------------

class NomicLangChainEmbedder(OllamaEmbeddings):

    _use_prefixes: bool = PrivateAttr(default=False)

    def __init__(self, use_prefixes: bool = False):

        super().__init__(
            model=EMBEDDING_MODEL,
            base_url=OLLAMA_URL
        )

        self._use_prefixes = use_prefixes

    # --------------------------------------------------
    # DOCUMENT EMBEDDINGS
    # --------------------------------------------------

    def embed_documents(
        self,
        texts: list[str]
    ) -> list[list[float]]:

        if not texts:
            return []

        if not all(
            isinstance(text, str) and text.strip()
            for text in texts
        ):
            raise ValueError(
                "All document texts must be non-empty strings."
            )

        if self._use_prefixes:

            processed_texts = [
                DOCUMENT_PREFIX + text.strip()
                for text in texts
            ]

        else:

            processed_texts = texts

        vectors = super().embed_documents(
            processed_texts
        )

        if len(vectors) != len(texts):
            raise RuntimeError(
                "Embedding count does not match document count."
            )

        for vector in vectors:

            if len(vector) != VECTOR_SIZE:
                raise ValueError(
                    f"Expected {VECTOR_SIZE} dimensions, "
                    f"received {len(vector)}."
                )

        return vectors

    # --------------------------------------------------
    # QUERY EMBEDDINGS
    # --------------------------------------------------

    def embed_query(
        self,
        query: str
    ) -> list[float]:

        if not query or not query.strip():
            raise ValueError(
                "Query cannot be empty."
            )

        if self._use_prefixes:

            processed_query = (
                QUERY_PREFIX + query.strip()
            )

        else:

            processed_query = query.strip()

        vector = super().embed_query(
            processed_query
        )

        if len(vector) != VECTOR_SIZE:
            raise ValueError(
                f"Expected {VECTOR_SIZE} dimensions, "
                f"received {len(vector)}."
            )

        return vector


# --------------------------------------------------
# TESTING
# --------------------------------------------------

def test_embedder(name: str, embedder: NomicLangChainEmbedder):

    print("\n" + "=" * 60)
    print(name)
    print("=" * 60)

    print(
        "LangChain compatible:",
        isinstance(embedder, Embeddings)
    )

    documents = [
        "ONGC reported revenue from operations during FY 2024-25.",
        "ONGC's crude oil and natural gas production performance.",
        "ONGC reported its consolidated financial performance."
    ]

    print("\nGenerating document embeddings...")

    document_vectors = embedder.embed_documents(
        documents
    )

    print("Document vectors:", len(document_vectors))
    print("Dimensions:", len(document_vectors[0]))

    print("\nGenerating query embedding...")

    query_vector = embedder.embed_query(
        "What was ONGC's revenue from operations in FY 2024-25?"
    )

    print("Query dimensions:", len(query_vector))

    print("\n[SUCCESS] Embedding test passed.")


# --------------------------------------------------
# EXECUTION
# --------------------------------------------------

if __name__ == "__main__":

    print("\nNOMIC EMBEDDING BENCHMARK")
    print("Model:", EMBEDDING_MODEL)

    # Configuration A: Original V1 behaviour
    baseline_embedder = NomicLangChainEmbedder(
        use_prefixes=False
    )

    test_embedder(
        "CONFIGURATION A: NOMIC WITHOUT PREFIXES",
        baseline_embedder
    )

    # Configuration B: Retrieval prefixes
    optimized_embedder = NomicLangChainEmbedder(
        use_prefixes=True
    )

    test_embedder(
        "CONFIGURATION B: NOMIC WITH RETRIEVAL PREFIXES",
        optimized_embedder
    )

    print("\n" + "=" * 60)
    print("ALL NOMIC EMBEDDING TESTS COMPLETED")
    print("=" * 60)
