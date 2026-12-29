import re

from app.library import MANUAL_INDEXES, distinct, selectable
from app.config import CENTRAL_HOST
from app.index_coverage import viewer_pipeline
from retrieval.vector_store import VectorStore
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
    if document_ids == []:
        return []
    docs = catalog(user, indexed_documents()["documents"])
    docs = [
        doc for doc in docs
        if doc["corpus"] == corpus and selectable(doc)
    ]
    docs = distinct(docs)
    allowed = {doc["document_id"] for doc in docs}
    if document_ids is not None:
        selected = set(document_ids)
        if not selected.issubset(allowed):
            raise HTTPException(403, "Some sources are unavailable. Refresh and review your selection.")
        allowed = selected
    if not allowed:
        return []
    if user["role"] != "Admin":
        pipeline = viewer_pipeline(corpus, allowed)
    elif CENTRAL_HOST and pipeline is None and corpus == "research":
        pipeline = "shared"
    if pipeline != "shared" and (key in PIPELINES or pipeline is not None):
        adapter = resolve_pipeline(key, pipeline)
    if adapter is not None:
        settings = {"query": query, "top_k": limit, "mode": mode, "document_ids": sorted(allowed)}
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

def financial_sources(hits, question, compact):
    """Keep table headings and nearby values together within the brief context budget."""
    aliases = next((group for group in Retriever.METRIC_ALIASES.values()
                    if any(re.search(r"\b" + re.escape(a) + r"\b", question, re.I) for a in group)), None)
    if not aliases:
        return []
    pattern = re.compile(r"\b(?:" + "|".join(re.escape(a).replace(r"\ ", r"\s+") for a in aliases) + r")\b", re.I)
    ranked = []
    for hit in hits:
        text = hit["text"]
        matches = list(pattern.finditer(text))
        def has_value(match):
            return bool(re.search(r"\d", text[match.end():match.end()+120]))
        match = max(matches, key=has_value, default=None)
        scope = str(hit.get("reporting_scope") or "").lower()
        score = (bool(match and has_value(match)), bool(match),
                 scope in ("standalone", "consolidated") and scope in question.lower())
        ranked.append((score, hit, match.start() if match else 0))
    ranked.sort(key=lambda item: item[0], reverse=True)
    if compact:
        ranked = ranked[:3]
    budget = min(1600, 2700 // len(ranked)) if compact else 1600
    sources = []
    for _, hit, pos in ranked:
        text = hit["text"]
        start = max(0, min(pos - budget // 2, len(text) - budget))
        excerpt = text[start:start+budget]
        if start:
            excerpt = text[:180] + "\n[…]\n" + excerpt[185:]
        sources.append({**hit, "excerpt": excerpt})
    return sources


def answer(hits, question, compact):
    if not hits:
        return {"answer":"No matching passage in your accessible documents.", "sources":[]}
    financial = financial_sources(hits, question, compact)
    sources = financial or [{**hit, "excerpt":hit["text"][:1600]} for hit in (hits[:1] if compact else hits)]
    model = LLMService()
    if compact and not financial:
        result = model.generate_brief(question, sources[0]["excerpt"])
    else:
        context = "\n\n".join(f"[{i}] {s['filename']} p. {s.get('page')}: {s['excerpt']}" for i,s in enumerate(sources,1))
        guidance = "Use only the supplied passages. Cite evidence and say when evidence is insufficient."
        if financial:
            guidance += (" Match the metric to its year, units and reporting scope using table headers."
                         " Separate standalone and consolidated figures. Never infer missing values or units."
                         " Cite each figure by source number.")
        if compact:
            result = model.generate_brief(question, context, guidance=guidance)
        else:
            result = model.generate(question, context, guidance)
    return {"answer":result, "sources":sources}

