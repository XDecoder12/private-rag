from app.library import MANUAL_INDEXES, distinct
from retrieval.vector_store import VectorStore
from fastapi import HTTPException
from app.access import CORPORA, catalog, identity
from app.routes.documents import indexed_documents
from retrieval.retriever import Retriever
from app.chat_pipelines import PIPELINES, resolve_pipeline
from generation.llm import LLMService

def search(request, corpus, query, limit, mode, pipeline=None):
    user = identity(request)
    if pipeline is not None and user["role"] != "Admin":
        raise HTTPException(403, "Only administrators can choose a pipeline.")
    if corpus == "ongc":
        corpus = "annual"
    if corpus not in CORPORA:
        raise HTTPException(422, "Unknown collection.")
    key = "ongc" if corpus == "annual" else corpus
    adapter = None
    if pipeline != "shared" and (key in PIPELINES or pipeline is not None):
        adapter = resolve_pipeline(key, pipeline)
    docs = catalog(user, indexed_documents()["documents"])
    docs = [d for d in docs if d["allowed"] and d["corpus"] == corpus and d.get("status") not in ("Not indexed", "processing", "deleting", "cleanup_required")]
    allowed = {doc["document_id"] for doc in distinct(docs)}
    if not allowed:
        return []
    if corpus == "research" and pipeline is None:
        adapter = None
    if adapter is not None:
        settings = {"query":query, "top_k":limit, "mode":mode}
        if key == "ongc" and adapter is PIPELINES["ongc"]["hardcoded"]:
            settings["document_ids"] = list(allowed)
        try:
            hits = adapter.retrieve(**settings)
        except RuntimeError as exc:
            raise HTTPException(503, str(exc)) from exc
    else:
        hits = []
        groups = {}
        for doc in docs:
            if doc["document_id"] in allowed:
                groups.setdefault(doc.get("collection"), set()).add(doc["document_id"])
        for collection, identifiers in groups.items():
            store = VectorStore(collection_name=collection, read_only=True) if collection in MANUAL_INDEXES else None
            try:
                engine = Retriever(vector_store=store) if store else Retriever()
                matches = engine.retrieve(query=query, top_k=limit, document_ids=list(identifiers), mode=mode)
                hits.extend(h for h in matches if h.get("document_id") in identifiers)
            finally:
                if store:
                    store.client.close()
        if len(groups) > 1:
            hits.sort(key=lambda h: h.get("rerank_score", h.get("score", 0)), reverse=True)
    return [hit for hit in hits if hit.get("document_id") in allowed][:limit]

def answer(hits, question, compact):
    if not hits:
        return {"answer":"No matching passage in your accessible documents.", "sources":[]}
    sources = [{**hit, "excerpt":hit["text"][:1600]} for hit in (hits[:1] if compact else hits)]
    model = LLMService()
    if compact:
        result = model.generate_brief(question, sources[0]["excerpt"])
    else:
        context = "\n\n".join(f"[{i}] {s['filename']} p. {s.get('page')}: {s['excerpt']}" for i,s in enumerate(sources,1))
        result = model.generate(question, context, "Use only the supplied passages. Cite evidence and say when evidence is insufficient.")
    return {"answer":result, "sources":sources}

