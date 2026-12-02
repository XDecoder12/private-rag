
from ingestion.embedder import Embedder
from retrieval.vector_store import VectorStore


def test_vector_store():

    embedder = Embedder()
    store = VectorStore()

    # Sample document chunks
    chunks = [
        {
            "chunk_id": 0,
            "page": 1,
            "text": "Regular inspection of oil pumps is essential for safe operations."
        },
        {
            "chunk_id": 1,
            "page": 2,
            "text": "Employees must follow equipment safety procedures and wear protective gear."
        },
        {
            "chunk_id": 2,
            "page": 3,
            "text": "Preventive maintenance helps reduce equipment failures."
        }
    ]

    # Generate embeddings
    texts = [chunk["text"] for chunk in chunks]

    embeddings = embedder.embed_texts(texts)

    # Insert into Qdrant
    store.add_chunks(
        chunks=chunks,
        embeddings=embeddings,
        document_id="TEST_DOC_001",
        filename="sample_maintenance.pdf"
    )

    # Search using an employee question
    question = "How can we prevent equipment failures?"

    query_vector = embedder.embed_query(question)

    results = store.search(
        query_vector=query_vector,
        top_k=3
    )

    print("\nSearch results:")

    for result in results:

        print("\nFilename:", result["filename"])
        print("Page:", result["page"])
        print("Score:", result["score"])
        print("Text:", result["text"])

    assert len(results) > 0

    print("\nVector storage and retrieval successful!")


if __name__ == "__main__":
    test_vector_store()
