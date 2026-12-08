
from generation.rag_pipeline import RAGPipeline


def run_interactive_rag():

    pipeline = RAGPipeline()

    print("\n" + "=" * 70)
    print("ONGC ANNUAL REPORT - RAG ASSISTANT")
    print("=" * 70)
    print("Ask any question about the ONGC annual reports.")
    print("Type 'exit' or 'quit' to stop.")
    print("=" * 70)

    while True:

        question = input("\nYou: ").strip()

        if question.lower() in ["exit", "quit"]:
            print("\nExiting RAG Assistant. Goodbye!")
            break

        if not question:
            continue

        try:
            print("\n" + "=" * 70)
            print("PROCESSING YOUR QUESTION...")
            print("=" * 70)

            result = pipeline.ask(question, top_k=5)

            print("\nGENERATED ANSWER:")
            print("-" * 70)
            print(result["answer"])

            print("\nSOURCE CITATIONS:")
            print("-" * 70)

            if result["sources"]:

                for index, source in enumerate(result["sources"], start=1):

                    print(f"\nSource {index}")
                    print("Document:", source["filename"])
                    print("Page:", source["page"])
                    print("Excerpt:", source["excerpt"][:400])

            else:
                print("No sources returned.")

            print("\n" + "=" * 70)

        except Exception as error:
            print("\nERROR:", error)
            print("Please try another question.")


if __name__ == "__main__":
    run_interactive_rag()
