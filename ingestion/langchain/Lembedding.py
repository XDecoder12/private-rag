
from langchain_ollama import OllamaEmbeddings
from langchain_core.embeddings import Embeddings

from app.config import OLLAMA_URL
from ingestion.langchain import BGE_M3_MODEL, EMBEDDING_MODEL


# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

VECTOR_SIZE = 1024

QUERY_INSTRUCTION = (
    "Instruct: Given a question about ONGC annual reports, "
    "retrieve relevant passages containing the answer. "
    "Pay attention to financial figures, reporting periods, "
    "units, standalone or consolidated reporting scope, "
    "operational metrics, and strategic information.\n"
    "Query: "
)


# --------------------------------------------------
# LANGCHAIN EMBEDDER
# --------------------------------------------------

class LangChainEmbedder(OllamaEmbeddings):

    def __init__(self, model=EMBEDDING_MODEL):
        if model not in (EMBEDDING_MODEL, BGE_M3_MODEL):
            raise ValueError(f"Unsupported LangChain embedding model: {model!r}.")

        super().__init__(
            model=model,
            base_url=OLLAMA_URL
        )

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

        vectors = super().embed_documents(texts)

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

        query = query.strip()
        if self.model == EMBEDDING_MODEL:
            query = QUERY_INSTRUCTION + query

        vector = super().embed_query(query)

        if len(vector) != VECTOR_SIZE:
            raise ValueError(
                f"Expected {VECTOR_SIZE} dimensions, "
                f"received {len(vector)}."
            )

        return vector


# --------------------------------------------------
# TESTING
# --------------------------------------------------

if __name__ == "__main__":

    embedder = LangChainEmbedder()

    print("\nChecking LangChain compatibility...")

    print(
        "Is LangChain Embeddings instance:",
        isinstance(embedder, Embeddings)
    )

    print("\nGenerating document embeddings...")

    sample_documents = [
        "ONGC reported revenue from operations during FY 2024-25.",
        "ONGC's oil and gas production performance."
    ]

    vectors = embedder.embed_documents(
        sample_documents
    )

    print("Document embeddings successful.")
    print("Number of vectors:", len(vectors))
    print("Vector dimensions:", len(vectors[0]))

    print("\nGenerating query embedding...")

    query_vector = embedder.embed_query(
        "What was ONGC's revenue from operations in FY 2024-25?"
    )

    print("Query embedding successful.")
    print("Query vector dimensions:", len(query_vector))

    print("\nQwen3 embedding test completed.")
