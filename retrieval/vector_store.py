
import uuid

from qdrant_client import QdrantClient, models


COLLECTION_NAME = "ongc_knowledge_base"
VECTOR_SIZE = 768


class VectorStore:

    def __init__(self):

        self.client = QdrantClient(
            url="http://localhost:6333"
        )

        self.create_collection()

    def create_collection(self):
        """Create the collection if it doesn't exist."""

        if not self.client.collection_exists(COLLECTION_NAME):

            self.client.create_collection(
                collection_name=COLLECTION_NAME,
                vectors_config=models.VectorParams(
                    size=VECTOR_SIZE,
                    distance=models.Distance.COSINE
                )
            )

            print("Collection created successfully!")

        else:
            print("Collection already exists!")

    def add_chunks(
        self,
        chunks: list[dict],
        embeddings: list[list[float]],
        document_id: str,
        filename: str
    ):
        """Store document chunks and their embeddings."""

        if len(chunks) != len(embeddings):
            raise ValueError(
                "Number of chunks and embeddings must match."
            )

        if not chunks:
            return

        points = []

        for chunk, embedding in zip(chunks, embeddings):

            if len(embedding) != VECTOR_SIZE:
                raise ValueError(
                    f"Expected {VECTOR_SIZE} dimensions."
                )

            # Generate a stable ID for each document chunk
            point_id = str(
                uuid.uuid5(
                    uuid.NAMESPACE_URL,
                    f"{document_id}:{chunk['chunk_id']}"
                )
            )

            points.append(
                models.PointStruct(
                    id=point_id,
                    vector=embedding,
                    payload={
                        "document_id": document_id,
                        "filename": filename,
                        "chunk_id": chunk["chunk_id"],
                        "page": chunk.get("page"),
                        "text": chunk["text"]
                    }
                )
            )

        self.client.upsert(
            collection_name=COLLECTION_NAME,
            points=points,
            wait=True
        )

        print(f"Successfully stored {len(points)} chunks!")

    def search(
        self,
        query_vector: list[float],
        top_k: int = 5
    ) -> list[dict]:
        """Find the most relevant document chunks."""

        if len(query_vector) != VECTOR_SIZE:
            raise ValueError(
                f"Expected query vector with {VECTOR_SIZE} dimensions."
            )

        results = self.client.query_points(
            collection_name=COLLECTION_NAME,
            query=query_vector,
            limit=top_k,
            with_payload=True
        )

        matches = []

        for point in results.points:

            matches.append({
                "score": point.score,
                "document_id": point.payload["document_id"],
                "filename": point.payload["filename"],
                "chunk_id": point.payload["chunk_id"],
                "page": point.payload["page"],
                "text": point.payload["text"]
            })

        return matches


if __name__ == "__main__":

    store = VectorStore()

    print(
        "Total stored points:",
        store.client.count(
            collection_name=COLLECTION_NAME,
            exact=True
        ).count
    )
