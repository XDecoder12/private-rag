from fastapi import FastAPI
from qdrant_client import QdrantClient

from app.config import QDRANT_URL, UPLOAD_DIR
from app.routes import chat, documents
from retrieval.vector_store import COLLECTION_NAME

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
    client = None
    try:
        client = QdrantClient(url=QDRANT_URL)
        points = client.count(collection_name=COLLECTION_NAME, exact=True).count
        qdrant_status = "connected"
    except Exception:
        points = None
        qdrant_status = "unreachable"
    finally:
        if client is not None:
            client.close()

    return {
        "status": "healthy" if qdrant_status == "connected" else "degraded",
        "service": "backend",
        "qdrant": qdrant_status,
        "stored_points": points,
    }
