import logging
import math
import re
import uuid
from collections import Counter

from qdrant_client import QdrantClient, models

from app.config import QDRANT_URL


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

    def __init__(self, *, collection_name=None, read_only=False, timeout=None):
        self.collection_name = COLLECTION_NAME if collection_name is None else collection_name
        self.client = QdrantClient(url=QDRANT_URL, timeout=timeout)
        if not read_only:
            self.create_collection()
        self.ensure_payload_indexes(create_missing=not read_only)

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

    def ensure_payload_indexes(self, *, create_missing=True):
        """Create missing indexes and report incompatible existing definitions."""
        schema = self.client.get_collection(self.collection_name).payload_schema or {}
        keyword_fields = ("document_id", "filename", "content_type", "reporting_scope", "table_id")
        expected = dict.fromkeys(keyword_fields, models.PayloadSchemaType.KEYWORD)
        expected["page"] = models.PayloadSchemaType.INTEGER
        expected["text"] = models.PayloadSchemaType.TEXT
        self._bm25_issue = None

        for field, field_type in expected.items():
            index = schema.get(field)
            if index is None:
                if not create_missing:
                    if field == "text":
                        self._bm25_issue = "Native BM25 requires a scored Qdrant 'text' index."
                    continue
                definition = field_type
                if field == "text":
                    definition = models.TextIndexParams(
                        type=models.TextIndexType.TEXT,
                        tokenizer=models.TokenizerType.WORD,
                        min_token_len=2,
                        max_token_len=30,
                        lowercase=True,
                        scoring=True,
                    )
                self.client.create_payload_index(
                    collection_name=self.collection_name, field_name=field,
                    field_schema=definition, wait=True,
                )
                continue

            issue = None
            if index.data_type != field_type:
                issue = f"Qdrant index {field!r} requires type {field_type.value} (found {index.data_type.value})."
            elif field == "text" and not getattr(index.params, "scoring", None):
                issue = "Native BM25 requires scoring enabled on the Qdrant 'text' index."
            elif field == "page" and getattr(index.params, "range", None) is False:
                issue = "The Qdrant 'page' integer index has range lookup disabled."

            if issue:
                logging.getLogger(__name__).warning("%s Existing index preserved.", issue)
                if field == "text":
                    self._bm25_issue = issue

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
        if document_ids is not None:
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

        if document_ids is not None and not document_ids:
            return []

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

        if document_ids is not None and not document_ids:
            return []

        if self._bm25_issue:
            raise RuntimeError(self._bm25_issue)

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

    def keyword_search(
        self,
        query: str,
        top_k: int = 10
    ) -> list[dict]:
        """Find and rank chunks matching query keywords using Qdrant's text index + BM25."""

        if not self._bm25_issue:
            return self.search_bm25(query, top_k) if query.strip() else []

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
            collection_name=self.collection_name,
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
        scored = self._format_results(points)

        for result, doc_tokens in zip(scored, doc_tokens_list):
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

            result["score"] = round(bm25_score, 6)

        scored.sort(key=lambda x: x["score"], reverse=True)
        return scored[:top_k]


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
