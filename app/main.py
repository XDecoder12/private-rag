from contextlib import asynccontextmanager
from pathlib import Path

from fastapi.staticfiles import StaticFiles
from fastapi import FastAPI
from qdrant_client import QdrantClient

from app.config import CENTRAL_HOST, QDRANT_URL, UPLOAD_DIR
from app.routes import chat, documents
from retrieval.vector_store import COLLECTION_NAME

@asynccontextmanager
async def lifespan(app):
    if CENTRAL_HOST:
        from deployment.device_access import initialize
        initialize()
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    yield


app = FastAPI(
    lifespan=lifespan,
    title="Private RAG Assistant",
    description="A fully local and privacy-first document intelligence system.",
    version="0.1.0",
)

from app.access import router as access_router
app.include_router(access_router)
if CENTRAL_HOST:
    from app.routes import devices
    app.include_router(devices.router)
app.include_router(documents.router)
app.include_router(chat.router)
app.mount("/ui", StaticFiles(directory=Path(__file__).with_name("web"), html=True), name="ui")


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
