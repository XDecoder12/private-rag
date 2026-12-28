
import time
import math

from retrieval.langchain.Lvector_store import LangChainVectorStore
from ingestion.langchain.Lnomic_embedding import NomicLangChainEmbedder


# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

CANDIDATE_COUNT = 50
DISPLAY_COUNT = 5


# --------------------------------------------------
# COSINE SIMILARITY
# --------------------------------------------------

def cosine_similarity(vector_a, vector_b):

    dot_product = sum(
        a * b for a, b in zip(vector_a, vector_b)
    )

    norm_a = math.sqrt(sum(a * a for a in vector_a))
    norm_b = math.sqrt(sum(b * b for b in vector_b))

    if norm_a == 0 or norm_b == 0:
        return 0.0

    return dot_product / (norm_a * norm_b)


# --------------------------------------------------
# RESULT DISPLAY
# --------------------------------------------------

def display_results(title, results):

    print("\n" + "=" * 70)
    print(title)
    print("=" * 70)

    if not results:
        print("No results found.")
        return

    for index, result in enumerate(
        results[:DISPLAY_COUNT], start=1
    ):

        metadata = result.get("metadata", {})

        print(f"\nRESULT {index}")
        print("-" * 60)

        print("Score:", round(result["score"], 5))
        print("Filename:", metadata.get("filename"))
        print("Page:", metadata.get("page"))
        print("Content Type:", metadata.get("content_type"))
        print("Reporting Scope:", metadata.get("reporting_scope"))
        print("Table ID:", metadata.get("table_id"))

        print("\nContent:")
        print(result.get("text", "")[:1000])


# --------------------------------------------------
# COMPARISON
# --------------------------------------------------

def compare_question(question, store, nomic):

    print("\n" + "=" * 70)
    print("QUESTION:", question)
    print("=" * 70)

    # ----------------------------------------------
    # QWEN3 RETRIEVAL
    # ----------------------------------------------

    print("\n[1] Retrieving candidates using Qwen3...")

    start_time = time.perf_counter()

    candidates = store.search(
        query=question,
        top_k=CANDIDATE_COUNT
    )

    qwen_time = time.perf_counter() - start_time

    if not candidates:
        print("Qwen3 returned no results.")
        return

    print("Candidates retrieved:", len(candidates))
    print("Retrieval time:", round(qwen_time, 3), "seconds")

    display_results(
        "QWEN3 - TOP 5 RESULTS",
        candidates
    )

    # ----------------------------------------------
    # NOMIC RERANKING
    # ----------------------------------------------

    print("\n[2] Reranking the same candidates using Nomic...")

    texts = [
        result["text"]
        for result in candidates
    ]

    start_time = time.perf_counter()

    document_vectors = nomic.embed_documents(texts)

    query_vector = nomic.embed_query(question)

    for index, result in enumerate(candidates):

        result["nomic_score"] = cosine_similarity(
            query_vector,
            document_vectors[index]
        )

    nomic_results = sorted(
        candidates,
        key=lambda result: result["nomic_score"],
        reverse=True
    )

    nomic_time = time.perf_counter() - start_time

    print(
        "Reranking time:",
        round(nomic_time, 3),
        "seconds"
    )

    # Adapt score key for common display function
    display_results(
        "NOMIC - TOP 5 RERANKED RESULTS",
        [
            {
                **result,
                "score": result["nomic_score"]
            }
            for result in nomic_results
        ]
    )

    print("\n" + "=" * 70)
    print("TIMING SUMMARY")
    print("=" * 70)

    print("Qwen3 retrieval:", round(qwen_time, 3), "seconds")
    print("Nomic reranking:", round(nomic_time, 3), "seconds")

    print(
        "\nNote: Nomic reranks only Qwen3's candidate results."
    )


# --------------------------------------------------
# MAIN
# --------------------------------------------------

def main():

    print("\n" + "=" * 70)
    print("ONGC RAG - QUICK EMBEDDING COMPARISON")
    print("=" * 70)

    print("\nInitializing Qwen3 Vector Store...")

    store = LangChainVectorStore()

    print("\nInitializing Nomic Embedder...")

    nomic = NomicLangChainEmbedder(
        use_prefixes=False
    )

    print("\n[SUCCESS] Both models initialized.")

    print("\nEnter one question at a time.")
    print("Type 'exit' to stop.")

    while True:

        print("\n" + "-" * 70)

        question = input("\nYou: ").strip()

        if question.lower() in ["exit", "quit"]:
            print("\nComparison tester closed.")
            break

        if not question:
            print("Please enter a question.")
            continue

        try:

            compare_question(
                question=question,
                store=store,
                nomic=nomic
            )

        except Exception as error:

            print("\n[ERROR]")
            print(type(error).__name__)
            print(str(error))


# --------------------------------------------------
# EXECUTION
# --------------------------------------------------

if __name__ == "__main__":
    main()
