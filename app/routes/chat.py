from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from generation.rag_pipeline import RAGPipeline
from retrieval.retriever import Retriever

router = APIRouter(prefix="/chat", tags=["Chat"])


class RetrieveRequest(BaseModel):
    query: str = Field(..., min_length=1)
    top_k: int = Field(default=5, ge=1, le=20)
    mode: Literal["hybrid", "dense"] = "hybrid"


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1)
    top_k: int = Field(default=5, ge=1, le=20)


@router.post("/retrieve")
def retrieve_chunks(payload: RetrieveRequest):
    try:
        retriever = Retriever()
        results = retriever.retrieve(
            query=payload.query,
            top_k=payload.top_k,
            mode=payload.mode,
        )
        return {
            "query": payload.query,
            "mode": payload.mode,
            "results": results,
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Retrieval failed: {exc}")


@router.post("/ask")
def ask_question(payload: AskRequest):
    try:
        pipeline = RAGPipeline()
        return pipeline.ask(
            question=payload.question,
            top_k=payload.top_k,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Generation failed: {exc}")