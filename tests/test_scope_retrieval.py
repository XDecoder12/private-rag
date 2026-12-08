
from retrieval.retriever import Retriever


def main():

    retriever = Retriever()

    question = (
        "Compare ONGC Standalone and ONGC Group "
        "EBITDA in FY 2024-25."
    )

    print("\nStarting scope-aware retrieval...")
    print("Question:", question)

    results = retriever.retrieve(
        query=question,
        top_k=10
    )

    if not results:
        print("\nNo results retrieved.")
        return

    for index, result in enumerate(results, start=1):

        print("\n" + "=" * 65)
        print(f"RESULT {index}")
        print("=" * 65)

        print("File:", result.get("filename"))
        print("Page:", result.get("page"))

        print("\nScores:")
        print("Vector score:", result.get("vector_score"))
        print("Keyword score:", result.get("keyword_score"))
        print("Metric score:", result.get("metric_score"))
        print("Year score:", result.get("year_score"))
        print("Scope score:", result.get("scope_score"))
        print("Final score:", result.get("rerank_score"))

        print("\nRetrieved content:")
        print(result.get("text", ""))

    print("\n" + "=" * 65)
    print("RETRIEVAL TEST COMPLETED")
    print("=" * 65)


if __name__ == "__main__":
    main()
