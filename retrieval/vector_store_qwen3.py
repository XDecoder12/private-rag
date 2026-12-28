import uuid

from qdrant_client import QdrantClient, models


COLLECTION_NAME = "ongc_qwen3_hardcoded"
VECTOR_SIZE = 1024


class VectorStore:
    collection_name = COLLECTION_NAME

    def __init__(self):
        self.client = QdrantClient(url="http://localhost:6333")
        self.create_collection()

    # =============================================
    # COLLECTION
    # =============================================

    def create_collection(self):
        if not self.client.collection_exists(self.collection_name):
            self.client.create_collection(
                collection_name=self.collection_name,
                vectors_config=models.VectorParams(
                    size=VECTOR_SIZE,
                    distance=models.Distance.COSINE
                )
            )
            print("Collection created successfully!")
        else:
            print("Collection already exists!")

        schema = self.client.get_collection(self.collection_name).payload_schema
        text_index = schema.get("text")
        if text_index is None or not getattr(text_index.params, "scoring", None):
            self.client.create_payload_index(
                collection_name=self.collection_name,
                field_name="text",
                field_schema=models.TextIndexParams(
                    type=models.TextIndexType.TEXT,
                    tokenizer=models.TokenizerType.WORD,
                    lowercase=True,
                    scoring=True
                ),
                wait=True
            )

    # =============================================
    # ADD CHUNKS
    # =============================================

    def add_chunks(self, chunks, embeddings, document_id, filename):
        if len(chunks) != len(embeddings):
            raise ValueError("Number of chunks and embeddings must match.")
        if not chunks:
            return

        points = []
        for chunk, embedding in zip(chunks, embeddings):
            if len(embedding) != VECTOR_SIZE:
                raise ValueError(f"Expected {VECTOR_SIZE} dimensions.")

            content_type = chunk.get("content_type", "text")
            table_id = chunk.get("table_id")
            point_key = (
                f"{document_id}:{content_type}:"
                f"{table_id or 'no_table'}:{chunk['chunk_id']}"
            )
            point_id = str(uuid.uuid5(uuid.NAMESPACE_URL, point_key))

            payload = {
                "document_id": document_id,
                "filename": filename,
                "chunk_id": chunk["chunk_id"],
                "page": chunk.get("page"),
                "content_type": content_type,
                "text": chunk["text"]
            }
            for field in ("table_id", "reporting_scope", "unit", "bbox"):
                value = chunk.get(field)
                if value is not None:
                    payload[field] = value

            points.append(models.PointStruct(
                id=point_id,
                vector=embedding,
                payload=payload
            ))

        batch_size = 100
        for i in range(0, len(points), batch_size):
            batch = points[i:i + batch_size]
            self.client.upsert(
                collection_name=self.collection_name,
                points=batch,
                wait=True
            )
            print(
                f"Uploaded {min(i + batch_size, len(points))}"
                f"/{len(points)} chunks for {filename}"
            )
        print(f"Successfully stored {len(points)} chunks!")

    # =============================================
    # DELETE DOCUMENT
    # =============================================

    def delete_document(self, document_id):
        self.client.delete(
            collection_name=self.collection_name,
            points_selector=models.FilterSelector(
                filter=models.Filter(must=[
                    models.FieldCondition(
                        key="document_id",
                        match=models.MatchValue(value=document_id)
                    )
                ])
            ),
            wait=True
        )
        print(f"Deleted existing chunks for document: {document_id}")

    # =============================================
    # BUILD SEARCH FILTER
    # =============================================

    def _build_filter(self, document_ids=None, content_type=None,
                      reporting_scope=None):
        conditions = []
        if document_ids:
            conditions.append(models.FieldCondition(
                key="document_id",
                match=models.MatchAny(any=document_ids)
            ))
        if content_type:
            conditions.append(models.FieldCondition(
                key="content_type",
                match=models.MatchValue(value=content_type)
            ))
        if reporting_scope:
            conditions.append(models.FieldCondition(
                key="reporting_scope",
                match=models.MatchValue(value=reporting_scope)
            ))
        return models.Filter(must=conditions) if conditions else None

    # =============================================
    # FORMAT SEARCH RESULTS
    # =============================================

    def _format_results(self, points):
        matches = []
        for point in points:
            payload = point.payload or {}
            matches.append({
                "score": getattr(point, "score", 0.0) or 0.0,
                "document_id": payload.get("document_id"),
                "filename": payload.get("filename"),
                "chunk_id": payload.get("chunk_id"),
                "page": payload.get("page"),
                "content_type": payload.get("content_type", "text"),
                "table_id": payload.get("table_id"),
                "reporting_scope": payload.get("reporting_scope"),
                "unit": payload.get("unit"),
                "bbox": payload.get("bbox"),
                "text": payload.get("text")
            })
        return matches

    # =============================================
    # DENSE VECTOR SEARCH
    # =============================================

    def search(self, query_vector, top_k=5, document_ids=None,
               content_type=None, reporting_scope=None):
        if len(query_vector) != VECTOR_SIZE:
            raise ValueError(f"Expected {VECTOR_SIZE} dimensions.")
        if top_k < 1:
            raise ValueError("top_k must be at least 1.")

        query_filter = self._build_filter(
            document_ids=document_ids,
            content_type=content_type,
            reporting_scope=reporting_scope
        )
        results = self.client.query_points(
            collection_name=self.collection_name,
            query=query_vector,
            query_filter=query_filter,
            limit=top_k,
            with_payload=True
        )
        return self._format_results(results.points)

    # =============================================
    # BM25 FULL-TEXT SEARCH
    # =============================================

    def search_bm25(self, query, top_k=100, document_ids=None,
                    content_type=None, reporting_scope=None):
        if not query or not query.strip():
            raise ValueError("BM25 query cannot be empty.")
        if top_k < 1:
            raise ValueError("top_k must be at least 1.")

        query_filter = self._build_filter(
            document_ids=document_ids,
            content_type=content_type,
            reporting_scope=reporting_scope
        )
        results = self.client.query_points(
            collection_name=self.collection_name,
            query=models.TextQuery(text=query),
            using="text",
            query_filter=query_filter,
            limit=top_k,
            with_payload=True
        )
        return self._format_results(results.points)

    # =============================================
    # ADJACENT TEXT CHUNK LOOKUP
    # =============================================

    def get_adjacent_text_chunks(self, seed_results, neighbors_each_side=1):
        """Fetch nearby text chunks from the same document only.

        The page filter is deliberately limited to the seed page +/- 1.
        Tables are excluded. Chunk IDs are then used to select the nearest
        preceding/following text chunks, avoiding unrelated distant content.
        """
        if neighbors_each_side < 1 or not seed_results:
            return {}

        output = {}
        seen_seed_keys = set()

        for seed in seed_results:
            if seed.get("content_type", "text") != "text":
                continue

            document_id = seed.get("document_id")
            seed_chunk_id = seed.get("chunk_id")
            seed_page = seed.get("page")
            if document_id is None or seed_chunk_id is None or seed_page is None:
                continue

            try:
                seed_chunk_id = int(seed_chunk_id)
                seed_page = int(seed_page)
            except (TypeError, ValueError):
                continue

            seed_key = (document_id, seed_chunk_id)
            if seed_key in seen_seed_keys:
                continue
            seen_seed_keys.add(seed_key)

            scroll_filter = models.Filter(must=[
                models.FieldCondition(
                    key="document_id",
                    match=models.MatchValue(value=document_id)
                ),
                models.FieldCondition(
                    key="content_type",
                    match=models.MatchValue(value="text")
                ),
                models.FieldCondition(
                    key="page",
                    range=models.Range(
                        gte=max(0, seed_page - 1),
                        lte=seed_page + 1
                    )
                )
            ])

            points, _ = self.client.scroll(
                collection_name=self.collection_name,
                scroll_filter=scroll_filter,
                limit=200,
                with_payload=True,
                with_vectors=False
            )

            candidates = []
            for point in points:
                payload = point.payload or {}
                chunk_id = payload.get("chunk_id")
                page = payload.get("page")
                if chunk_id is None or page is None:
                    continue
                try:
                    chunk_id = int(chunk_id)
                    page = int(page)
                except (TypeError, ValueError):
                    continue
                if chunk_id == seed_chunk_id:
                    continue
                candidates.append((chunk_id, page, payload))

            before = sorted(
                (item for item in candidates if item[0] < seed_chunk_id),
                key=lambda item: item[0],
                reverse=True
            )[:neighbors_each_side]
            after = sorted(
                (item for item in candidates if item[0] > seed_chunk_id),
                key=lambda item: item[0]
            )[:neighbors_each_side]

            neighbours = []
            for chunk_id, page, payload in sorted(before + after,
                                                   key=lambda item: item[0]):
                neighbours.append({
                    "score": 0.0,
                    "document_id": payload.get("document_id"),
                    "filename": payload.get("filename"),
                    "chunk_id": chunk_id,
                    "page": page,
                    "content_type": payload.get("content_type", "text"),
                    "table_id": payload.get("table_id"),
                    "reporting_scope": payload.get("reporting_scope"),
                    "unit": payload.get("unit"),
                    "bbox": payload.get("bbox"),
                    "text": payload.get("text")
                })

            output[seed_key] = neighbours

        return output
