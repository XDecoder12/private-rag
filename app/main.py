from fastapi import FastAPI

from app.config import UPLOAD_DIR
from app.routes import chat, documents
from retrieval.vector_store import COLLECTION_NAME, VectorStore

app = FastAPI(
    title="Private RAG Assistant",
    description="A fully local and privacy-first document intelligence system.",
    version="0.1.0",
)

app.include_router(documents.router)
app.include_router(chat.router)


@app.on_event("startup")
def ensure_upload_dir():
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


@app.get("/")
async def root():
    return {
        "application": "Private RAG Assistant",
        "status": "running",
        "version": "0.1.0",
    }


@app.get("/health")
async def health():
    try:
        store = VectorStore()
        points = store.client.count(collection_name=COLLECTION_NAME, exact=True).count
        qdrant_status = "connected"
    except Exception:
        points = None
        qdrant_status = "unreachable"

    return {
        "status": "healthy",
        "service": "backend",
        "qdrant": qdrant_status,
        "stored_points": points,
    }