
from ingestion.embedder import Embedder
from retrieval.vector_store import VectorStore


class Retriever:

    def __init__(self):

        self.embedder = Embedder()
        self.vector_store = VectorStore()

    def retrieve(
        self,
        query: str,
        top_k: int = 5
    ) -> list[dict]:
        """
        Retrieve relevant document chunks for a question.
        """

        if not query.strip():
            raise ValueError("Query cannot be empty.")

        # Convert question into a vector
        query_vector = self.embedder.embed_query(query)

        # Search Qdrant
        results = self.vector_store.search(
            query_vector=query_vector,
            top_k=top_k
        )

        return results


if __name__ == "__main__":

    retriever = Retriever()

    question = "How can equipment failures be prevented?"

    results = retriever.retrieve(
        query=question,
        top_k=3
    )

    print("\nRetrieved passages:")

    for result in results:

        print("\nDocument:", result["filename"])
        print("Page:", result["page"])
        print("Similarity:", result["score"])
        print("Content:", result["text"])
