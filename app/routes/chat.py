from fastapi import Request
from app.scoped_chat import search, answer
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.chat_pipelines import resolve_pipeline
from generation.llm import LLMService

router = APIRouter(prefix="/chat", tags=["Chat"])


class RetrieveRequest(BaseModel):
    query: str = Field(..., min_length=1)
    top_k: int = Field(default=5, ge=1, le=20)
    mode: Literal["hybrid", "dense"] = "hybrid"
    corpus: str = Field(default="ongc", min_length=1)
    pipeline: str | None = Field(default=None, min_length=1)


class AskRequest(BaseModel):
    compact: bool = False
    question: str = Field(..., min_length=1)
    top_k: int = Field(default=5, ge=1, le=20)
    corpus: str = Field(default="ongc", min_length=1)
    pipeline: str | None = Field(default=None, min_length=1)


@router.post("/retrieve")
def retrieve_chunks(payload: RetrieveRequest, request: Request):
    hits = search(request, payload.corpus, payload.query, payload.top_k, payload.mode, payload.pipeline)
    return {"query":payload.query, "mode":payload.mode, "results":hits}

@router.post("/ask")
def ask_question(payload: AskRequest, request: Request):
    hits = search(request, payload.corpus, payload.question, payload.top_k, "hybrid", payload.pipeline)
    try:
        return answer(hits, payload.question, payload.compact)
    except RuntimeError as exc:
        raise HTTPException(503, "Local generation failed. Search results remain available.") from exc
