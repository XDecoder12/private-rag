
from ingestion.embedder_nomic import Embedder


def test_embedder():

    embedder = Embedder()

    texts = [
        "Equipment maintenance procedures.",
        "Industrial safety guidelines.",
        "Oil and gas production operations."
    ]

    vectors = embedder.embed_texts(texts)

    assert len(vectors) == len(texts)
    assert all(len(vector) == 768 for vector in vectors)

    query_vector = embedder.embed_query(
        "How is equipment maintained?"
    )

    assert len(query_vector) == 768

    print("Embedding test successful!")
    print("Document vectors:", len(vectors))
    print("Dimensions:", len(vectors[0]))
    print("Query dimensions:", len(query_vector))


if __name__ == "__main__":
    test_embedder()
