
from retrieval.retriever import Retriever


def test_ongc_retrieval():

    retriever = Retriever()

    questions = [
        "What was ONGC's revenue from operations in FY 2024-25?",
        "What was ONGC's total revenue in FY 2024-25?",
        "What was ONGC's profit after tax in FY 2024-25?"
    ]

    for question in questions:

        print("\n" + "=" * 100)
        print("QUESTION:", question)
        print("=" * 100)

        results = retriever.retrieve(
            query=question,
            top_k=5
        )

        if not results:
            print("No matching chunks found.")
            continue

        for index, result in enumerate(results, start=1):

            print(f"\n--- RESULT {index} ---")

            print("File:", result.get("filename"))
            print("Page:", result.get("page"))
            print("Chunk ID:", result.get("chunk_id"))

            print("Vector Score:", result.get("vector_score"))
            print("Keyword Score:", result.get("keyword_score"))
            print("Metric Score:", result.get("metric_score"))
            print("Year Score:", result.get("year_score"))
            print("Final Score:", result.get("rerank_score"))

            print("\nRetrieved Text:")
            print(result.get("text"))


if __name__ == "__main__":
    test_ongc_retrieval()
