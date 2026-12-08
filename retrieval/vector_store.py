import math
import re
import uuid
from collections import Counter

from qdrant_client import QdrantClient, models


COLLECTION_NAME = "ongc_knowledge_base"
VECTOR_SIZE = 768

_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does",
    "for", "from", "how", "in", "is", "it", "of", "on", "or", "that", "the",
    "this", "to", "was", "we", "what", "when", "where", "which", "who", "why",
    "with",
}


def _tokenize(text: str) -> list[str]:
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    filtered = [t for t in tokens if len(t) > 1 and t not in _STOPWORDS]
    return filtered if filtered else tokens


class VectorStore:

    def __init__(self):

        self.client = QdrantClient(
            url="http://localhost:6333"
        )

        self.create_collection()
        self.ensure_payload_indexes()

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

    def ensure_payload_indexes(self):
        """Create full-text and keyword payload indexes if missing (no re-ingestion needed)."""

        info = self.client.get_collection(COLLECTION_NAME)
        existing = info.payload_schema or {}

        if "text" not in existing:
            self.client.create_payload_index(
                collection_name=COLLECTION_NAME,
                field_name="text",
                field_schema=models.TextIndexParams(
                    type=models.TextIndexType.TEXT,
                    tokenizer=models.TokenizerType.WORD,
                    min_token_len=2,
                    max_token_len=30,
                    lowercase=True,
                ),
            )

        for field in ("document_id", "filename"):
            if field not in existing:
                self.client.create_payload_index(
                    collection_name=COLLECTION_NAME,
                    field_name=field,
                    field_schema=models.PayloadSchemaType.KEYWORD,
                )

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
        """Find the most relevant document chunks via dense vector similarity."""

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

    def keyword_search(
        self,
        query: str,
        top_k: int = 10
    ) -> list[dict]:
        """Find and rank chunks matching query keywords using Qdrant's text index + BM25."""

        query_tokens = list(dict.fromkeys(_tokenize(query)))
        if not query_tokens:
            return []

        text_filter = models.Filter(
            should=[
                models.FieldCondition(
                    key="text",
                    match=models.MatchText(text=token)
                )
                for token in query_tokens
            ]
        )

        points, _ = self.client.scroll(
            collection_name=COLLECTION_NAME,
            scroll_filter=text_filter,
            limit=max(top_k * 10, 100),
            with_payload=True,
            with_vectors=False
        )

        if not points:
            return []

        # BM25 scoring over the matched candidate chunks
        doc_tokens_list = [_tokenize(p.payload["text"]) for p in points]
        n_docs = len(doc_tokens_list)
        avgdl = sum(len(t) for t in doc_tokens_list) / n_docs

        df = Counter()
        for tokens in doc_tokens_list:
            for term in set(tokens):
                if term in query_tokens:
                    df[term] += 1

        k1 = 1.5
        b = 0.75
        scored = []

        for point, doc_tokens in zip(points, doc_tokens_list):
            tf = Counter(doc_tokens)
            dl = len(doc_tokens)
            bm25_score = 0.0

            for term in query_tokens:
                freq = tf.get(term, 0)
                if freq == 0:
                    continue
                idf = math.log((n_docs - df[term] + 0.5) / (df[term] + 0.5) + 1.0)
                denom = freq + k1 * (1.0 - b + b * (dl / avgdl))
                bm25_score += idf * (freq * (k1 + 1.0)) / denom

            scored.append({
                "score": round(bm25_score, 6),
                "document_id": point.payload["document_id"],
                "filename": point.payload["filename"],
                "chunk_id": point.payload["chunk_id"],
                "page": point.payload["page"],
                "text": point.payload["text"],
            })

        scored.sort(key=lambda x: x["score"], reverse=True)
        return scored[:top_k]


if __name__ == "__main__":

    store = VectorStore()

    print(
        "Total stored points:",
        store.client.count(
            collection_name=COLLECTION_NAME,
            exact=True
        ).count
    )