
from generation.rag_pipeline import RAGPipeline


def test_rag_pipeline():

    pipeline = RAGPipeline()

    question = "How can equipment failures be prevented?"

    result = pipeline.ask(question, top_k=3)

    print("\nQUESTION:")
    print(question)

    print("\nGENERATED ANSWER:")
    print(result["answer"])

    print("\nSOURCE CITATIONS:")

    for source in result["sources"]:
        print(f"Document: {source['filename']}")
        print(f"Page: {source['page']}")
        print(f"Excerpt: {source['excerpt'][:150]}")

    assert result["answer"]
    assert isinstance(result["sources"], list)


if __name__ == "__main__":
    test_rag_pipeline()
