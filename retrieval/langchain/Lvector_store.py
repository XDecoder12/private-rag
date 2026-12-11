
import uuid
from typing import Optional

from qdrant_client import QdrantClient, models
from langchain_core.documents import Document

from app.config import QDRANT_URL
from ingestion.langchain.Lembedding import LangChainEmbedder


# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

COLLECTION_NAME = "ongc_knowledge_base_v2"

VECTOR_SIZE = 1024

UPLOAD_BATCH_SIZE = 100

CLIENT_TIMEOUT = 120


# --------------------------------------------------
# LANGCHAIN VECTOR STORE
# --------------------------------------------------

class LangChainVectorStore:
    collection_name = COLLECTION_NAME

    def __init__(self, *, read_only=False):

        print("\nConnecting to local Qdrant...")

        self.client = QdrantClient(
            url=QDRANT_URL,
            timeout=CLIENT_TIMEOUT
        )

        self.embedder = LangChainEmbedder()

        if read_only:
            if not self.client.collection_exists(COLLECTION_NAME):
                raise RuntimeError(f"LangChain collection {COLLECTION_NAME!r} is missing.")
        else:
            self.create_collection()

        vectors = self.client.get_collection(COLLECTION_NAME).config.params.vectors
        if not isinstance(vectors, models.VectorParams) or (
            vectors.size != VECTOR_SIZE or vectors.distance != models.Distance.COSINE
        ):
            raise RuntimeError("LangChain v2 requires an unnamed 1,024-dimensional cosine vector.")

    # --------------------------------------------------
    # COLLECTION MANAGEMENT
    # --------------------------------------------------

    def create_collection(self):

        if self.client.collection_exists(COLLECTION_NAME):

            collection_info = self.client.get_collection(
                collection_name=COLLECTION_NAME
            )

            current_size = collection_info.config.params.vectors.size

            if current_size != VECTOR_SIZE:

                print(
                    f"[WARNING] Existing V2 vector size: {current_size}"
                )

                if collection_info.points_count != 0:

                    raise RuntimeError(
                        "V2 collection contains data. "
                        "Refusing to delete or recreate it."
                    )

                print(
                    "[INFO] V2 is empty. Recreating it "
                    "with the new embedding dimensions..."
                )

                self.client.delete_collection(
                    collection_name=COLLECTION_NAME
                )

                self.client.create_collection(
                    collection_name=COLLECTION_NAME,
                    vectors_config=models.VectorParams(
                        size=VECTOR_SIZE,
                        distance=models.Distance.COSINE
                    )
                )

                print(
                    f"[SUCCESS] V2 recreated with {VECTOR_SIZE} dimensions."
                )

            else:

                print(
                    f"[EXISTS] Collection: {COLLECTION_NAME}"
                )

        else:

            print(
                f"[CREATING] Collection: {COLLECTION_NAME}"
            )

            self.client.create_collection(
                collection_name=COLLECTION_NAME,
                vectors_config=models.VectorParams(
                    size=VECTOR_SIZE,
                    distance=models.Distance.COSINE
                )
            )

            print("[SUCCESS] Collection created.")

        self.create_payload_indexes()

    # --------------------------------------------------
    # PAYLOAD INDEXES
    # --------------------------------------------------

    def create_payload_indexes(self):

        print("\nChecking Qdrant payload indexes...")

        collection_info = self.client.get_collection(
            COLLECTION_NAME
        )

        existing_schema = collection_info.payload_schema or {}

        keyword_indexes = [
            "metadata.document_id",
            "metadata.filename",
            "metadata.content_type",
            "metadata.table_id",
            "metadata.reporting_scope"
        ]

        integer_indexes = [
            "metadata.page",
            "metadata.chunk_id"
        ]

        # Keyword indexes
        for field_name in keyword_indexes:

            if field_name in existing_schema:

                print(f"[EXISTS] {field_name}")
                continue

            print(f"[CREATING] {field_name}")

            try:

                self.client.create_payload_index(
                    collection_name=COLLECTION_NAME,
                    field_name=field_name,
                    field_schema=models.PayloadSchemaType.KEYWORD,
                    wait=True
                )

                print(f"[SUCCESS] {field_name}")

            except Exception as e:

                print(f"[ERROR] Index creation failed: {field_name}")
                raise e

        # Integer indexes
        for field_name in integer_indexes:

            if field_name in existing_schema:

                print(f"[EXISTS] {field_name}")
                continue

            print(f"[CREATING] {field_name}")

            try:

                self.client.create_payload_index(
                    collection_name=COLLECTION_NAME,
                    field_name=field_name,
                    field_schema=models.PayloadSchemaType.INTEGER,
                    wait=True
                )

                print(f"[SUCCESS] {field_name}")

            except Exception as e:

                print(f"[ERROR] Index creation failed: {field_name}")
                raise e

        # Full-text index for BM25
        if "text" not in existing_schema:

            print("[CREATING] text full-text index")

            try:

                self.client.create_payload_index(
                    collection_name=COLLECTION_NAME,
                    field_name="text",
                    field_schema=models.TextIndexParams(
                        type=models.TextIndexType.TEXT,
                        tokenizer=models.TokenizerType.WORD,
                        lowercase=True,
                        min_token_len=2,
                        max_token_len=20,
                        scoring=True
                    ),
                    wait=True
                )

                print("[SUCCESS] text full-text index")

            except Exception as e:

                print("[ERROR] Full-text index creation failed.")
                raise e

        else:

            print("[EXISTS] text full-text index")

        print("\nPayload index check completed.")

    # --------------------------------------------------
    # POINT ID GENERATION
    # --------------------------------------------------

    @staticmethod
    def generate_point_id(
        document_id: str,
        metadata: dict
    ) -> str:

        content_type = metadata.get(
            "content_type",
            "text"
        )

        table_id = metadata.get(
            "table_id",
            "no_table"
        )

        chunk_id = metadata.get("chunk_id")

        if chunk_id is None:

            raise ValueError(
                "Document metadata must contain chunk_id."
            )

        unique_key = (
            f"{document_id}:"
            f"{content_type}:"
            f"{table_id}:"
            f"{chunk_id}"
        )

        return str(
            uuid.uuid5(
                uuid.NAMESPACE_DNS,
                unique_key
            )
        )

    # --------------------------------------------------
    # DOCUMENT INSERTION
    # --------------------------------------------------

    def add_documents(
        self,
        documents: list[Document],
        ids: list[str],
        batch_size: int = UPLOAD_BATCH_SIZE
    ) -> list[str]:

        if len(documents) != len(ids):

            raise ValueError(
                "Number of documents and IDs must match."
            )

        if not documents:

            print("[INFO] No documents to upload.")
            return []

        if batch_size <= 0:

            raise ValueError(
                "Batch size must be greater than zero."
            )

        if len(set(ids)) != len(ids):

            raise ValueError(
                "Duplicate point IDs detected."
            )

        for document in documents:

            if not isinstance(document, Document):

                raise TypeError(
                    "Every item must be a LangChain Document."
                )

            if not document.page_content.strip():

                raise ValueError(
                    "Document content cannot be empty."
                )

            metadata = document.metadata

            if not metadata.get("document_id"):

                raise ValueError(
                    "Missing document_id in metadata."
                )

            if metadata.get("chunk_id") is None:

                raise ValueError(
                    "Missing chunk_id in metadata."
                )

        uploaded_ids = []

        total_documents = len(documents)

        print(
            f"\nUploading {total_documents} documents "
            f"to {COLLECTION_NAME}..."
        )

        for start in range(0, total_documents, batch_size):

            end = min(
                start + batch_size,
                total_documents
            )

            batch_documents = documents[start:end]
            batch_ids = ids[start:end]

            print(
                f"[UPLOAD] Documents {start + 1} to {end}"
            )

            vectors = self.embedder.embed_documents([doc.page_content for doc in batch_documents])
            points = [
                models.PointStruct(
                    id=point_id, vector=vector,
                    payload={"text": doc.page_content, "metadata": doc.metadata},
                )
                for point_id, vector, doc in zip(batch_ids, vectors, batch_documents)
            ]
            self.client.upsert(collection_name=COLLECTION_NAME, points=points, wait=True)
            returned_ids = batch_ids

            uploaded_ids.extend(returned_ids)

            print(
                f"[SUCCESS] Uploaded {len(returned_ids)} documents."
            )

        print(
            f"\nUpload completed: {len(uploaded_ids)} documents."
        )

        return uploaded_ids

    # --------------------------------------------------
    # FILTER BUILDER
    # --------------------------------------------------

    @staticmethod
    def build_filter(
        filters: Optional[dict] = None
    ) -> Optional[models.Filter]:

        if not filters:

            return None

        conditions = []

        supported_fields = {
            "document_id": "metadata.document_id",
            "filename": "metadata.filename",
            "content_type": "metadata.content_type",
            "table_id": "metadata.table_id",
            "reporting_scope": "metadata.reporting_scope",
            "page": "metadata.page",
            "chunk_id": "metadata.chunk_id"
        }

        for field, value in filters.items():

            if value is None:
                continue

            if field not in supported_fields:

                raise ValueError(
                    f"Unsupported filter field: {field}"
                )

            match = (
                models.MatchAny(any=list(value))
                if isinstance(value, (list, tuple))
                else models.MatchValue(value=value)
            )
            conditions.append(
                models.FieldCondition(
                    key=supported_fields[field],
                    match=match
                )
            )

        if not conditions:

            return None

        return models.Filter(
            must=conditions
        )

    # --------------------------------------------------
    # DENSE VECTOR SEARCH - LANGCHAIN
    # --------------------------------------------------

    def search(
        self,
        query: str,
        top_k: int = 5,
        filters: Optional[dict] = None
    ) -> list[dict]:

        if not query or not query.strip():

            raise ValueError(
                "Search query cannot be empty."
            )

        if top_k <= 0:

            raise ValueError(
                "top_k must be greater than zero."
            )

        return self.search_by_vector(self.embedder.embed_query(query), top_k, filters)

    # --------------------------------------------------
    # BM25 FULL-TEXT SEARCH - NATIVE QDRANT
    # --------------------------------------------------

    def search_by_vector(self, query_vector, top_k, filters=None):
        results = self.client.query_points(
            collection_name=COLLECTION_NAME,
            query=query_vector,
            limit=top_k,
            query_filter=self.build_filter(filters),
            with_payload=True,
            with_vectors=False,
        )
        return [self._point_result(point) for point in results.points]

    @staticmethod
    def _point_result(point):
        payload = point.payload or {}
        return {
            **(payload.get("metadata") or {}),
            "_id": point.id,
            "text": payload.get("text", ""),
            "score": float(getattr(point, "score", 0.0)),
        }

    def require_bm25_index(self):
        schema = self.client.get_collection(COLLECTION_NAME).payload_schema or {}
        index = schema.get("text")
        if index is None or not getattr(index.params, "scoring", None):
            raise RuntimeError(
                f"{COLLECTION_NAME!r} requires a BM25-scored Qdrant text index for hybrid retrieval."
            )

    def search_bm25(
        self,
        query: str,
        top_k: int = 5,
        filters: Optional[dict] = None
    ) -> list[dict]:

        if not query or not query.strip():

            raise ValueError(
                "Search query cannot be empty."
            )

        if top_k <= 0:

            raise ValueError(
                "top_k must be greater than zero."
            )

        query_filter = self.build_filter(filters)

        response = self.client.query_points(
            collection_name=COLLECTION_NAME,
            query=models.TextQuery(
                text=query
            ),
            using="text",
            query_filter=query_filter,
            limit=top_k,
            with_payload=True
        )

        return [self._point_result(point) for point in response.points]

    def get_report_document_ids(self, filename, document_ids=None):
        report_filter = self.build_filter({"filename": filename, "document_id": document_ids})
        ids = []
        while True:
            if ids:
                report_filter.must_not = [models.FieldCondition(
                    key="metadata.document_id", match=models.MatchAny(any=ids)
                )]
            points, _ = self.client.scroll(
                COLLECTION_NAME, scroll_filter=report_filter, limit=1,
                with_payload=["metadata.document_id"], with_vectors=False,
            )
            if not points:
                return ids
            doc_id = self._point_result(points[0]).get("document_id")
            if not doc_id:
                return ids
            ids.append(doc_id)

    def get_adjacent_text_chunks(self, seeds, neighbors_each_side=1):
        if neighbors_each_side < 1:
            return {}
        neighbors = {}
        for seed in seeds:
            doc_id, chunk_id, page = (seed.get(key) for key in ("document_id", "chunk_id", "page"))
            if seed.get("content_type") != "text" or not doc_id:
                continue
            if not isinstance(chunk_id, int) or not isinstance(page, int):
                continue
            key = (doc_id, chunk_id)
            if key in neighbors:
                continue
            nearby = self.build_filter({"document_id": doc_id, "content_type": "text"})
            nearby.must.append(models.FieldCondition(
                key="metadata.page", range=models.Range(gte=page - 1, lte=page + 1)
            ))
            candidates = []
            offset = None
            while True:
                points, offset = self.client.scroll(
                    COLLECTION_NAME, scroll_filter=nearby, offset=offset,
                    limit=200, with_payload=True, with_vectors=False,
                )
                for point in points:
                    result = self._point_result(point)
                    other_id = result.get("chunk_id")
                    if isinstance(other_id, int) and other_id != chunk_id:
                        candidates.append(result)
                if offset is None:
                    break
            candidates.sort(key=lambda item: item["chunk_id"])
            before = [item for item in candidates if item["chunk_id"] < chunk_id]
            after = [item for item in candidates if item["chunk_id"] > chunk_id]
            neighbors[key] = before[-neighbors_each_side:] + after[:neighbors_each_side]
        return neighbors

    # --------------------------------------------------
    # DOCUMENT POINT LOOKUP
    # --------------------------------------------------

    def get_document_point_ids(
        self,
        document_id: str
    ) -> list[str]:

        if not document_id:

            raise ValueError(
                "document_id cannot be empty."
            )

        points, next_offset = self.client.scroll(
            collection_name=COLLECTION_NAME,
            scroll_filter=models.Filter(
                must=[
                    models.FieldCondition(
                        key="metadata.document_id",
                        match=models.MatchValue(
                            value=document_id
                        )
                    )
                ]
            ),
            limit=256,
            with_payload=False,
            with_vectors=False
        )

        point_ids = []

        while True:

            point_ids.extend(
                str(point.id) for point in points
            )

            if next_offset is None:
                break

            points, next_offset = self.client.scroll(
                collection_name=COLLECTION_NAME,
                offset=next_offset,
                scroll_filter=models.Filter(
                    must=[
                        models.FieldCondition(
                            key="metadata.document_id",
                            match=models.MatchValue(
                                value=document_id
                            )
                        )
                    ]
                ),
                limit=256,
                with_payload=False,
                with_vectors=False
            )

        return point_ids

    # --------------------------------------------------
    # DOCUMENT DELETION
    # --------------------------------------------------

    def delete_document(
        self,
        document_id: str
    ):

        if not document_id:

            raise ValueError(
                "document_id cannot be empty."
            )

        print(
            f"\nDeleting document: {document_id}"
        )

        self.client.delete(
            collection_name=COLLECTION_NAME,
            points_selector=models.FilterSelector(
                filter=models.Filter(
                    must=[
                        models.FieldCondition(
                            key="metadata.document_id",
                            match=models.MatchValue(
                                value=document_id
                            )
                        )
                    ]
                )
            ),
            wait=True
        )

        print("[SUCCESS] Document deleted.")

    # --------------------------------------------------
    # COLLECTION INFORMATION
    # --------------------------------------------------

    def get_collection_info(self):

        return self.client.get_collection(
            collection_name=COLLECTION_NAME
        )


# --------------------------------------------------
# TESTING
# --------------------------------------------------

if __name__ == "__main__":

    try:

        store = LangChainVectorStore()

        info = store.get_collection_info()

        print("\n========== COLLECTION INFO ==========")

        print(f"Collection: {COLLECTION_NAME}")
        print(f"Status: {info.status}")
        print(f"Points: {info.points_count}")
        print(f"Vector size: {VECTOR_SIZE}")

        print("\nVector store is ready.")

    except Exception as e:

        print("\n========== VECTOR STORE ERROR ==========")

        print(type(e).__name__)
        print(str(e))

        raise
