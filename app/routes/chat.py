from fastapi import Request
from app.scoped_chat import search, answer
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.access import CORPORA, admin, catalog, identity
from app import scoped_chat
from app.library import distinct, selectable
from app.index_coverage import admin_options, LANGCHAIN
from app.config import QDRANT_URL
from ingestion.langchain import MODEL_COLLECTIONS
from qdrant_client import QdrantClient

router = APIRouter(prefix="/chat", tags=["Chat"])


class SourceSelection(BaseModel):
    document_ids: list[str] | None = Field(
        default=None, description="Omit for all accessible sources in this collection. An empty list searches none."
    )


class RetrieveRequest(SourceSelection):
    query: str = Field(..., min_length=1)
    top_k: int = Field(default=5, ge=1, le=20)
    mode: Literal["hybrid", "dense"] = "hybrid"
    corpus: str = Field(default="ongc", min_length=1)
    pipeline: str | None = Field(default=None, min_length=1)


class AskRequest(SourceSelection):
    compact: bool = False
    question: str = Field(..., min_length=1)
    top_k: int = Field(default=5, ge=1, le=20)
    corpus: str = Field(default="ongc", min_length=1)
    pipeline: str | None = Field(default=None, min_length=1)


@router.get("/pipelines")
def pipeline_choices(request: Request):
    admin(request)
    docs = distinct([doc for doc in catalog(identity(request), scoped_chat.indexed_documents()["documents"])
                     if selectable(doc)])
    client = QdrantClient(url=QDRANT_URL, timeout=3)
    try:
        coverage = admin_options(docs, client)
        unavailable = [name for name, model in LANGCHAIN.items()
                       if not client.collection_exists(MODEL_COLLECTIONS[model])]
    finally:
        client.close()
    choices = {}
    for corpus in CORPORA:
        groups = [coverage.get(d["document_id"], []) for d in docs if d["corpus"] == corpus]
        choices[corpus] = [name for name in ("shared", *LANGCHAIN)
                           if groups and all(name in group for group in groups)]
    return {"choices": choices, "unavailable": unavailable, "coverage": coverage}


@router.post("/retrieve")
def retrieve_chunks(payload: RetrieveRequest, request: Request):
    hits = search(request, payload.corpus, payload.query, payload.top_k, payload.mode, payload.pipeline, payload.document_ids)
    return {"query":payload.query, "mode":payload.mode, "results":hits}

@router.post("/ask")
def ask_question(payload: AskRequest, request: Request):
    hits = search(request, payload.corpus, payload.question, payload.top_k, "hybrid", payload.pipeline, payload.document_ids)
    try:
        return answer(hits, payload.question, payload.compact)
    except RuntimeError as exc:
        raise HTTPException(503, "Local generation failed. Search results remain available.") from exc
