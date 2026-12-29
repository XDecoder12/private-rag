"""Check the same payload field used by the LangChain retrieval filter."""
from qdrant_client import QdrantClient, models
from qdrant_client.http.exceptions import ResponseHandlingException, UnexpectedResponse

from app.chat_pipelines import DISABLED_PIPELINES
from app.config import QDRANT_URL
from ingestion.langchain import BGE_M3_MODEL, EMBEDDING_MODEL, MODEL_COLLECTIONS

LANGCHAIN = {"langchain_bge_m3": BGE_M3_MODEL, "langchain_v2": EMBEDDING_MODEL}


def covered_ids(client, pipeline, ids):
    if f"ongc:{pipeline}" in DISABLED_PIPELINES or not ids:
        return set()
    collection = MODEL_COLLECTIONS[LANGCHAIN[pipeline]]
    try:
        if not client.collection_exists(collection):
            return set()
        present = set()
        for doc_id in ids:
            points, _ = client.scroll(
                collection, limit=1, with_payload=False, with_vectors=False,
                scroll_filter=models.Filter(must=[models.FieldCondition(
                    key="metadata.document_id", match=models.MatchValue(value=doc_id)
                )]),
            )
            if points:
                present.add(doc_id)
        return present
    except (ResponseHandlingException, UnexpectedResponse):
        return set()


def viewer_pipeline(corpus, ids):
    if corpus == "annual":
        client = QdrantClient(url=QDRANT_URL, timeout=3)
        try:
            if covered_ids(client, "langchain_bge_m3", ids) == ids:
                return "langchain_bge_m3"
        finally:
            client.close()
    return "shared"


def admin_options(docs, client):
    # inventory already verified the primary/manual chunks for these rows.
    options = {d["document_id"]: ["shared"] for d in docs if d.get("chunk_count", 0) > 0}
    annual = {d["document_id"] for d in docs
              if d["corpus"] == "annual" and d["document_id"] in options}
    for pipeline in LANGCHAIN:
        for doc_id in covered_ids(client, pipeline, annual):
            options[doc_id].append(pipeline)
    return options
