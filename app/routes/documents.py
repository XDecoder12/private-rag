import uuid
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile
from qdrant_client import models

from app.config import UPLOAD_DIR
from ingestion.chunker import chunk_pages
from ingestion.embedder import Embedder
from ingestion.extractor import extract_document
from ingestion.loader import MAX_FILE_SIZE, SUPPORTED_EXTENSIONS
from retrieval.vector_store import COLLECTION_NAME, VectorStore

router = APIRouter(prefix="/documents", tags=["Documents"])


@router.post("/upload")
async def upload_document(file: UploadFile = File(...)):
    if not file.filename:
        raise HTTPException(status_code=400, detail="Filename is required.")

    safe_name = Path(file.filename).name
    extension = Path(safe_name).suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file format: {extension}. Allowed: {sorted(SUPPORTED_EXTENSIONS)}",
        )

    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(content) > MAX_FILE_SIZE:
        raise HTTPException(status_code=400, detail="Document exceeds the 50 MB limit.")

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    document_id = uuid.uuid4().hex[:12]
    saved_path = UPLOAD_DIR / f"{document_id}_{safe_name}"
    saved_path.write_bytes(content)

    try:
        pages = extract_document(saved_path)
        chunks = chunk_pages(pages)
        if not chunks:
            raise ValueError("No text chunks could be created from the document.")

        embedder = Embedder()
        embeddings = embedder.embed_texts([c["text"] for c in chunks])

        store = VectorStore()
        store.add_chunks(
            chunks=chunks,
            embeddings=embeddings,
            document_id=document_id,
            filename=safe_name,
        )
    except ValueError as exc:
        saved_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        saved_path.unlink(missing_ok=True)
        raise HTTPException(status_code=503, detail=f"Ingestion failed: {exc}")

    return {
        "document_id": document_id,
        "filename": safe_name,
        "pages_extracted": len(pages),
        "chunks_stored": len(chunks),
    }


@router.get("")
def list_documents():
    store = VectorStore()
    docs: dict[str, dict] = {}
    offset = None

    while True:
        points, next_offset = store.client.scroll(
            collection_name=COLLECTION_NAME,
            limit=250,
            offset=offset,
            with_payload=["document_id", "filename"],
            with_vectors=False,
        )
        for point in points:
            doc_id = point.payload.get("document_id")
            if not doc_id:
                continue
            if doc_id not in docs:
                docs[doc_id] = {
                    "document_id": doc_id,
                    "filename": point.payload.get("filename"),
                    "chunk_count": 0,
                }
            docs[doc_id]["chunk_count"] += 1

        if next_offset is None:
            break
        offset = next_offset

    return {"documents": list(docs.values())}


@router.delete("/{document_id}")
def delete_document(document_id: str):
    store = VectorStore()
    store.client.delete(
        collection_name=COLLECTION_NAME,
        points_selector=models.FilterSelector(
            filter=models.Filter(
                must=[
                    models.FieldCondition(
                        key="document_id",
                        match=models.MatchValue(value=document_id),
                    )
                ]
            )
        ),
        wait=True,
    )
    return {"status": "deleted", "document_id": document_id}