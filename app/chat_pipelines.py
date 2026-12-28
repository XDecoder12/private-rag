"""Server-owned chat pipeline registry. New corpora register adapters here."""

import os
from functools import partial

from fastapi import HTTPException

from app.corpus_adapters import ChatPipeline, manuals, research
from generation.rag_pipeline import RAGPipeline
from ingestion.langchain import BGE_M3_MODEL, EMBEDDING_MODEL
from retrieval.retriever import Retriever


def _hardcoded_retrieve(**kwargs):
    return Retriever().retrieve(**kwargs)


def _hardcoded_ask(**kwargs):
    return RAGPipeline().ask(**kwargs)


def _langchain_retrieve(query, top_k, mode, document_ids=None, *, model=EMBEDDING_MODEL):
    from retrieval.langchain.Lretriever import LangChainHybridRetriever
    from retrieval.langchain.Lvector_store import LangChainVectorStore

    if document_ids == []:
        return []
    store = LangChainVectorStore(read_only=True, model=model)
    try:
        if mode == "dense":
            return store.search(query, top_k=top_k, filters={"document_id": document_ids})
        retriever = LangChainHybridRetriever(store=store, top_k=top_k, document_ids=document_ids)
        return [{**doc.metadata, "text": doc.page_content} for doc in retriever.invoke(query)]
    finally:
        store.client.close()


def _langchain_ask(*, model=EMBEDDING_MODEL, **kwargs):
    from generation.langchain_rag_pipeline import LangChainRAGPipeline
    from retrieval.langchain.Lvector_store import LangChainVectorStore

    store = LangChainVectorStore(read_only=True, model=model)
    try:
        return LangChainRAGPipeline(store=store).ask(**kwargs)
    finally:
        store.client.close()


PIPELINES = {
    "ongc": {
        "hardcoded": ChatPipeline(_hardcoded_retrieve, _hardcoded_ask),
        "langchain_v2": ChatPipeline(_langchain_retrieve, _langchain_ask, answer_top_k=8),
        "langchain_bge_m3": ChatPipeline(
            partial(_langchain_retrieve, model=BGE_M3_MODEL),
            partial(_langchain_ask, model=BGE_M3_MODEL),
            answer_top_k=8,
        ),
    },
}
DEFAULT_PIPELINES = {"ongc": os.getenv("ONGC_DEFAULT_PIPELINE", "hardcoded").strip()}
for registrations in (research.HARDCODED_PIPELINES, manuals.HARDCODED_PIPELINES):
    for corpus, adapter in registrations.items():
        if corpus in PIPELINES:
            raise RuntimeError(f"Duplicate chat corpus {corpus!r}.")
        PIPELINES[corpus] = {"hardcoded": adapter}
        DEFAULT_PIPELINES[corpus] = "hardcoded"

DISABLED_PIPELINES = {
    token.strip()
    for token in os.getenv("RAG_DISABLED_PIPELINES", "").split(",")
    if token.strip()
}


def resolve_pipeline(corpus, pipeline):
    options = PIPELINES.get(corpus)
    if options is None:
        raise HTTPException(status_code=422, detail=f"Unknown chat corpus: {corpus!r}.")
    selected = DEFAULT_PIPELINES.get(corpus) if pipeline is None else pipeline
    adapter = options.get(selected)
    if adapter is None:
        status = 503 if pipeline is None else 422
        raise HTTPException(status_code=status, detail=f"No chat pipeline {selected!r} for {corpus!r}.")
    if f"{corpus}:{selected}" in DISABLED_PIPELINES:
        raise HTTPException(status_code=503, detail=f"The {corpus!r} pipeline {selected!r} is disabled.")
    return adapter
