"""Research-paper adapter for the shared chat endpoints."""
from app.corpus_adapters import ChatPipeline
from retrieval.research.pipeline import ResearchPipeline


def retrieve(query, top_k, mode, document_ids=None):
    # Managed uploads have opaque catalog IDs. Directory papers use content hashes.
    managed = {}
    if document_ids is not None:
        from app.routes.documents import document_repository, UPLOAD_DIR

        selected = set(document_ids)
        for row in document_repository().list_all():
            key = row["document_id"]
            path = UPLOAD_DIR / row["stored_name"]
            if key in selected and row["status"] == "ready" and path.parent == UPLOAD_DIR:
                managed[key] = (path, row["filename"])
    return ResearchPipeline(managed=managed, document_ids=document_ids).retrieve(
        query=query, top_k=top_k, mode=mode
    )


def ask(question, top_k):
    return ResearchPipeline().ask(question=question, top_k=top_k)


HARDCODED_PIPELINES = {"research": ChatPipeline(retrieve, ask)}
