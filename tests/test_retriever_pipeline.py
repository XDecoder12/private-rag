
from retrieval.retriever import Retriever


def test_retriever():

    retriever = Retriever()

    question = "How can equipment failures be prevented?"

    results = retriever.retrieve(
        query=question,
        top_k=3
    )

    assert len(results) > 0

    print("\nRetrieval successful!")

    for result in results:

        print("\nSource:", result["filename"])
        print("Page:", result["page"])
        print("Score:", result["score"])
        print("Text:", result["text"])


if __name__ == "__main__":
    test_retriever()
