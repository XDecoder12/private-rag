
from retrieval.langchain.Lvector_store import LangChainVectorStore


# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

TOP_K = 5


# --------------------------------------------------
# BM25 RETRIEVAL TESTER
# --------------------------------------------------

def main():

    print("\n" + "=" * 65)
    print("ONGC RAG V2 - BM25 RETRIEVAL TESTER")
    print("=" * 65)

    print("\nInitializing Qdrant Vector Store...")

    store = LangChainVectorStore()

    print("[SUCCESS] BM25 retrieval system ready.")

    print("\nCollection:", "ongc_knowledge_base_v2")
    print("Top K:", TOP_K)

    print("\nEnter your questions one at a time.")
    print("Type 'exit' to stop.")

    while True:

        print("\n" + "-" * 65)

        question = input("\nYou: ").strip()

        if question.lower() in ["exit", "quit"]:

            print("\nExiting BM25 tester.")
            break

        if not question:

            print("[WARNING] Please enter a question.")
            continue

        try:

            print("\nSearching using BM25...")

            results = store.search_bm25(
                query=question,
                top_k=TOP_K
            )

            if not results:

                print("\nNo relevant results found.")
                continue

            print(
                f"\nRetrieved {len(results)} results."
            )

            print("\n" + "=" * 65)

            for index, result in enumerate(results, start=1):

                print(f"\nRESULT {index}")

                print("-" * 65)

                print("Score:", result.get("score"))

                print("Filename:", result.get("filename"))

                print("Page:", result.get("page"))

                print(
                    "Content Type:",
                    result.get("content_type")
                )

                print(
                    "Reporting Scope:",
                    result.get("reporting_scope")
                )

                print("Unit:", result.get("unit"))

                print("Table ID:", result.get("table_id"))

                print("\nContent:\n")

                print(
                    result.get("text", "")[:2000]
                )

                print("\n" + "-" * 65)

        except Exception as e:

            print("\n[RETRIEVAL ERROR]")

            print(type(e).__name__)
            print(str(e))


# --------------------------------------------------
# EXECUTION
# --------------------------------------------------

if __name__ == "__main__":

    main()
