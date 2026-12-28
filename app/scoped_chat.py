from fastapi import HTTPException
from app.access import CORPORA, catalog, identity
from app.routes.documents import indexed_documents
from retrieval.retriever import Retriever
from app.chat_pipelines import PIPELINES, resolve_pipeline
from generation.llm import LLMService

def search(request, corpus, query, limit, mode, pipeline=None, document_ids=None):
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
    allowed = {
        doc["document_id"] for doc in docs
        if doc["allowed"] and doc["corpus"] == corpus and doc.get("status") in (None, "ready")
    }
    if document_ids is not None:
        selected = set(document_ids)
        if not selected.issubset(allowed):
            raise HTTPException(403, "Some sources are unavailable. Refresh and review your selection.")
        allowed = selected
    if not allowed:
        return []
    if adapter is not None:
        settings = {"query": query, "top_k": limit, "mode": mode, "document_ids": sorted(allowed)}
        try:
            hits = adapter.retrieve(**settings)
        except RuntimeError as exc:
            raise HTTPException(503, str(exc)) from exc
    else:
        hits = Retriever().retrieve(query=query, top_k=limit, document_ids=sorted(allowed), mode=mode)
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

