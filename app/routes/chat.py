from fastapi import Request
from app.scoped_chat import search, answer
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.access import CORPORA, admin
from app.config import QDRANT_URL
from ingestion.langchain import MODEL_COLLECTIONS, EMBEDDING_MODEL, BGE_M3_MODEL
from qdrant_client import QdrantClient
from app.chat_pipelines import DISABLED_PIPELINES, PIPELINES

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
    choices = {}
    client = QdrantClient(url=QDRANT_URL, timeout=3)
    unavailable = []
    try:
        for pipeline, model in (("langchain_v2", EMBEDDING_MODEL), ("langchain_bge_m3", BGE_M3_MODEL)):
            try:
                ready = client.collection_exists(MODEL_COLLECTIONS[model])
            except Exception:
                ready = False
            if not ready:
                unavailable.append(pipeline)
    finally:
        client.close()
    for corpus in CORPORA:
        key = "ongc" if corpus == "annual" else corpus
        choices[corpus] = [
            name for name in PIPELINES.get(key, {})
            if f"{key}:{name}" not in DISABLED_PIPELINES
        ] + ["shared"]
    return {"choices": choices, "unavailable": unavailable}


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
