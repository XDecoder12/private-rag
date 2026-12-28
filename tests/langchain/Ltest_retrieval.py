
from retrieval.langchain.Lretriever import LangChainHybridRetriever


def main():

    retriever = LangChainHybridRetriever(top_k=5)

    questions = [
        "What was ONGC's revenue from operations in FY 2024-25?",
        "What were ONGC's major strategic priorities during FY 2024-25?",
        "What was ONGC's production performance during FY 2024-25?",
        "What is the difference between ONGC standalone and consolidated financial performance?",
        "What were ONGC's major operational achievements during FY 2024-25?"
    ]

    for question in questions:

        print("\n" + "=" * 80)
        print("QUESTION:", question)
        print("=" * 80)

        results = retriever.invoke(question)

        for index, document in enumerate(results, start=1):
            result = document.metadata

            print(f"\n--- RESULT {index} ---")

            print("Dense score:", result.get("dense_score"))
            print("BM25 score:", result.get("bm25_score"))
            print("Rerank score:", result.get("rerank_score"))
            print("Adjacent context:", result.get("is_adjacent_context"))
            print("Page:", result.get("page"))
            print("Type:", result.get("content_type"))
            print("Table:", result.get("table_id"))

            print("\nContent:")
            print(document.page_content[:1200])


if __name__ == "__main__":

    main()
