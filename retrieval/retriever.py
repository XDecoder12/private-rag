from ingestion.embedder import Embedder
from retrieval.vector_store import VectorStore


class Retriever:

    def __init__(self):

        self.embedder = Embedder()
        self.vector_store = VectorStore()

    @staticmethod
    def _reciprocal_rank_fusion(
        dense_results: list[dict],
        bm25_results: list[dict],
        k: int = 60
    ) -> list[dict]:
        """Combine dense and BM25 ranked lists using Reciprocal Rank Fusion (RRF)."""

        fused: dict[tuple, dict] = {}

        for rank, item in enumerate(dense_results, start=1):
            key = (item["document_id"], item["chunk_id"])
            if key not in fused:
                fused[key] = {
                    **item,
                    "score": 0.0,
                    "dense_score": item["score"],
                    "bm25_score": None,
                }
            fused[key]["score"] += 1.0 / (k + rank)

        for rank, item in enumerate(bm25_results, start=1):
            key = (item["document_id"], item["chunk_id"])
            if key not in fused:
                fused[key] = {
                    **item,
                    "score": 0.0,
                    "dense_score": None,
                    "bm25_score": item["score"],
                }
            else:
                fused[key]["bm25_score"] = item["score"]
            fused[key]["score"] += 1.0 / (k + rank)

        ranked = sorted(fused.values(), key=lambda x: x["score"], reverse=True)
        for item in ranked:
            item["score"] = round(item["score"], 6)

        return ranked

    def retrieve(
        self,
        query: str,
        top_k: int = 5,
        mode: str = "hybrid"
    ) -> list[dict]:
        """
        Retrieve relevant document chunks for a question.
        mode: "hybrid" (dense + BM25 + RRF) or "dense" (baseline vector search).
        """

        if not query.strip():
            raise ValueError("Query cannot be empty.")

        query_vector = self.embedder.embed_query(query)

        if mode == "dense":
            return self.vector_store.search(
                query_vector=query_vector,
                top_k=top_k
            )

        if mode != "hybrid":
            raise ValueError("mode must be 'hybrid' or 'dense'.")

        candidate_k = max(top_k * 4, 20)

        dense_results = self.vector_store.search(
            query_vector=query_vector,
            top_k=candidate_k
        )
        bm25_results = self.vector_store.keyword_search(
            query=query,
            top_k=candidate_k
        )

        fused_results = self._reciprocal_rank_fusion(dense_results, bm25_results)
        return fused_results[:top_k]


if __name__ == "__main__":

    retriever = Retriever()

    question = "How can equipment failures be prevented?"

    results = retriever.retrieve(
        query=question,
        top_k=3,
        mode="hybrid"
    )

    print("\nRetrieved passages:")

    for result in results:

        print("\nDocument:", result["filename"])
        print("Page:", result["page"])
        print("RRF Score:", result["score"])
        print("Dense:", result.get("dense_score"), "| BM25:", result.get("bm25_score"))
        print("Content:", result["text"])