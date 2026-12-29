from app.library import inventory, distinct, selectable
from fastapi import Request
from app.access import admin, catalog, identity, classify, CORPORA
import uuid
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile

from app.config import CENTRAL_HOST, DOCUMENT_DB_PATH, UPLOAD_DIR
from app.document_repository import DocumentRepository
from ingestion.ingest import DocumentIngestor
from ingestion.loader import MAX_FILE_SIZE, SUPPORTED_EXTENSIONS
from retrieval.vector_store import COLLECTION_NAME, VectorStore

router = APIRouter(prefix="/documents", tags=["Documents"])


@lru_cache(maxsize=1)
def document_repository():
    return DocumentRepository(DOCUMENT_DB_PATH)



@router.post("/upload")
def upload_document(request: Request, file: UploadFile = File(...), corpus: str='annual'):
    admin(request)
    if corpus not in CORPORA:
        raise HTTPException(422, 'Unknown collection.')
    if not file.filename:
        raise HTTPException(status_code=400, detail="Filename is required.")

    safe_name = Path(file.filename).name
    if len(safe_name) > 150 or any(c in safe_name for c in ':<>|?*"'):
        raise HTTPException(400, "Choose a simple filename.")
    extension = Path(safe_name).suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file format: {extension}. Allowed: {sorted(SUPPORTED_EXTENSIONS)}",
        )

    content = file.file.read(MAX_FILE_SIZE + 1)
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(content) > MAX_FILE_SIZE:
        raise HTTPException(status_code=400, detail="Document exceeds the 50 MB limit.")

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    document_id = uuid.uuid4().hex[:12]
    saved_path = UPLOAD_DIR / f"{document_id}_{safe_name}"
    repository = document_repository()
    repository.create(document_id, safe_name, saved_path.name)

    classify(request, document_id, corpus, False)
    ingestor = None
    try:
        saved_path.write_bytes(content)
        ingestor = DocumentIngestor()
        result = ingestor.ingest_document(
            saved_path, document_id=document_id, filename=safe_name
        )
        repository.set_status(document_id, "ready", pages=result["total_pages"], chunks=result["total_chunks"])
    except Exception as exc:
        if ingestor is not None:
            try:
                ingestor.vector_store.delete_document(document_id)
            except Exception as cleanup_error:
                repository.set_status(document_id, "cleanup_required")
                raise HTTPException(
                    status_code=503,
                    detail={"message": "Ingestion failed and cleanup could not be completed.", "document_id": document_id},
                ) from cleanup_error
        try:
            saved_path.unlink(missing_ok=True)
            repository.remove(document_id)
        except Exception as cleanup_error:
            repository.set_status(document_id, "cleanup_required")
            raise HTTPException(
                status_code=503,
                detail={"message": "Ingestion failed and cleanup could not be completed.", "document_id": document_id},
            ) from cleanup_error
        if isinstance(exc, ValueError):
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        raise HTTPException(status_code=503, detail="Ingestion failed.") from exc

    return {
        "document_id": document_id,
        "filename": safe_name,
        "pages_extracted": result["total_pages"],
        "chunks_stored": result["total_chunks"],
    }


@router.get("")
def list_documents(request: Request):
    user = identity(request)
    docs = catalog(user, indexed_documents()["documents"])
    result = []
    for doc in distinct(docs):
        if not doc["allowed"]:
            doc = {k:doc[k] for k in ("document_id","filename","corpus","allowed","status_request")}
        result.append(dict(doc, selectable=selectable(doc)))
    return {"documents":result}


def indexed_documents():
    store = VectorStore()
    try:
        docs = inventory(UPLOAD_DIR, document_repository().list_all(), store.client, COLLECTION_NAME)
        return {"documents": docs}
    finally:
        store.client.close()


@router.delete("/{document_id}")
def delete_document(document_id: str, request: Request):
    admin(request)
    repository = document_repository()
    record = repository.get(document_id)
    if record and not repository.begin_delete(document_id):
        raise HTTPException(status_code=409, detail="Document is still processing.")

    store = VectorStore()
    store.delete_document(document_id)

    if record:
        stored_name = record["stored_name"]
        if Path(stored_name).name != stored_name:
            raise HTTPException(status_code=500, detail="Invalid stored document path.")
        (UPLOAD_DIR / stored_name).unlink(missing_ok=True)
        repository.remove(document_id)

    from app.access import database
    with database() as db:
        db.execute("DELETE FROM grants WHERE doc=?", (document_id,))
        db.execute("DELETE FROM catalog WHERE doc=?", (document_id,))
    return {"status": "deleted", "document_id": document_id}
