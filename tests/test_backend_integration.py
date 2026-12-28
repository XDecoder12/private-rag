from pathlib import Path
from unittest.mock import Mock, patch

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.document_repository import DocumentRepository
from ingestion.ingest import DocumentIngestor


@pytest.fixture
def client(tmp_path, monkeypatch):
    upload_dir = tmp_path / "uploads"
    monkeypatch.setattr("app.routes.documents.UPLOAD_DIR", upload_dir)
    repo = DocumentRepository(tmp_path / "db" / "documents.sqlite3")
    monkeypatch.setattr("app.routes.documents.document_repository", lambda: repo)
    from app import access
    monkeypatch.setattr(access,"DOCUMENT_DB_PATH",tmp_path/"access-test.db")
    with access.database() as db:
        db.execute("INSERT INTO users VALUES(?,?,?,?)",("tester","Admin",b"test",access.digest("test",b"test")))
    client = TestClient(app)
    assert client.post("/access/login",json={"name":"tester","role":"Admin","password":"test"}).is_success
    return client


def test_upload_calls_document_ingestor(client):
    ingestor = Mock()
    ingestor.ingest_document.return_value = {"total_pages": 2, "total_chunks": 3}
    with patch("app.routes.documents.DocumentIngestor", return_value=ingestor):
        response = client.post("/documents/upload", files={"file": ("synthetic.pdf", b"%PDF-fake", "application/pdf")})
    assert response.status_code == 200
    payload = response.json()
    assert payload["filename"] == "synthetic.pdf"
    assert payload["pages_extracted"] == 2
    args, kwargs = ingestor.ingest_document.call_args
    assert Path(args[0]).name == f'{payload["document_id"]}_synthetic.pdf'
    assert kwargs == {"document_id": payload["document_id"], "filename": "synthetic.pdf"}


def test_upload_rolls_back_new_document_on_failure(client, tmp_path):
    ingestor = Mock()
    ingestor.ingest_document.side_effect = RuntimeError("simulated private detail")
    with patch("app.routes.documents.DocumentIngestor", return_value=ingestor):
        response = client.post("/documents/upload", files={"file": ("synthetic.pdf", b"%PDF-fake", "application/pdf")})
    assert response.status_code == 503
    assert "simulated private detail" not in response.text
    document_id = ingestor.ingest_document.call_args.kwargs["document_id"]
    ingestor.vector_store.delete_document.assert_called_once_with(document_id)
    assert not list((tmp_path / "uploads").iterdir())


def test_ingestor_preserves_explicit_id_and_original_filename():
    ingestor = DocumentIngestor.__new__(DocumentIngestor)
    ingestor.vector_store = Mock()
    ingestor.generate_embeddings = Mock(return_value=[[0.0] * 768])
    ingestor.get_existing_point_ids = Mock(return_value=[])
    ingestor.remove_obsolete_points = Mock(return_value=0)
    pages = [{"page": 1, "text": "synthetic passage"}]
    chunks = [{"chunk_id": 0, "page": 1, "content_type": "text", "text": "synthetic passage"}]
    with patch("ingestion.ingest.validate_document", return_value=Path("/fake/abc_synthetic.pdf")), patch("ingestion.ingest.extract_document", return_value=pages), patch("ingestion.ingest.chunk_pages", return_value=chunks):
        result = ingestor.ingest_document("/fake/abc_synthetic.pdf", document_id="abc", filename="synthetic.pdf")
    assert result["document_id"] == "abc"
    assert result["filename"] == "synthetic.pdf"
    assert ingestor.vector_store.add_chunks.call_args.kwargs["filename"] == "synthetic.pdf"
    assert ingestor.vector_store.add_chunks.call_args.kwargs["document_id"] == "abc"


def test_metadata_persists_and_tracks_status(tmp_path):
    database = tmp_path / "metadata" / "docs.sqlite3"
    first = DocumentRepository(database)
    first.create("abc", "sample.pdf", "abc_sample.pdf")
    assert not first.begin_delete("abc")
    first.set_status("abc", "ready", pages=2, chunks=3)
    second = DocumentRepository(database)
    assert second.get("abc")["chunks"] == 3
    assert second.begin_delete("abc")
    assert second.begin_delete("abc")
    second.remove("abc")
    assert first.get("abc") is None


def test_delete_removes_index_file_and_metadata(client, tmp_path):
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    saved = upload_dir / "abc_synthetic.pdf"
    saved.write_bytes(b"%PDF-test")
    from app.routes.documents import document_repository
    repo = document_repository()
    repo.create("abc", "synthetic.pdf", saved.name)
    repo.set_status("abc", "ready", pages=1, chunks=1)
    store = Mock()
    with patch("app.routes.documents.VectorStore", return_value=store):
        response = client.delete("/documents/abc")
    assert response.status_code == 200
    store.delete_document.assert_called_once_with("abc")
    assert not saved.exists()
    assert repo.get("abc") is None


def test_delete_failure_is_retryable(client, tmp_path):
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    saved = upload_dir / "abc_synthetic.pdf"
    saved.write_bytes(b"%PDF-test")
    from app.routes.documents import document_repository
    repo = document_repository()
    repo.create("abc", "synthetic.pdf", saved.name)
    repo.set_status("abc", "ready", pages=1, chunks=1)
    store = Mock()
    store.delete_document.side_effect = [RuntimeError("offline"), None]
    with patch("app.routes.documents.VectorStore", return_value=store):
        with pytest.raises(RuntimeError):
            client.delete("/documents/abc")
        assert saved.exists()
        assert repo.get("abc")["status"] == "deleting"
        assert client.delete("/documents/abc").status_code == 200
    assert not saved.exists()
    assert repo.get("abc") is None


def test_legacy_qdrant_documents_are_listed(client, tmp_path):
    folder = tmp_path / "uploads"
    folder.mkdir()
    (folder / "legacy.pdf").write_bytes(b"legacy")
    store = Mock()
    point = Mock(payload={"document_id": "legacy", "filename": "legacy.pdf"})
    store.client.scroll.return_value = ([point], None)
    with patch("app.routes.documents.VectorStore", return_value=store):
        response = client.get("/documents")
    assert response.status_code == 200
    doc, = response.json()["documents"]
    assert doc["document_id"] == "legacy" and doc["filename"] == "legacy.pdf"
    assert doc["chunk_count"] == 1 and doc["allowed"] and not doc["managed"]


def test_upload_runs_real_extraction_and_chunking(client, tmp_path, monkeypatch):
    import pymupdf
    upload_dir = tmp_path / "uploads"
    monkeypatch.setattr("ingestion.loader.UPLOAD_DIR", upload_dir)
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), "Synthetic test document for backend ingestion.")
    pdf_bytes = document.tobytes()
    document.close()
    store = Mock()
    store.client.scroll.return_value = ([], None)
    with patch("ingestion.ingest.Embedder") as embedder, patch("ingestion.ingest.VectorStore", return_value=store):
        embedder.return_value.embed_texts.side_effect = lambda texts: [[0.0] * 768 for _ in texts]
        response = client.post("/documents/upload", files={"file": ("example.pdf", pdf_bytes, "application/pdf")})
    assert response.status_code == 200
    document_id = response.json()["document_id"]
    uploaded = store.add_chunks.call_args.kwargs
    assert uploaded["document_id"] == document_id
    assert uploaded["filename"] == "example.pdf"
    assert "Synthetic test document" in uploaded["chunks"][0]["text"]
    from app.routes.documents import document_repository
    assert document_repository().get(document_id)["status"] == "ready"


def test_text_file_validation_and_ingestion(tmp_path, monkeypatch):
    from ingestion.extractor import extract_document
    monkeypatch.setattr("ingestion.loader.UPLOAD_DIR", tmp_path)
    path = tmp_path / "sample.txt"
    path.write_text("Synthetic engineering note.", encoding="utf-8")
    result = extract_document(path)
    assert result[0]["text"] == "Synthetic engineering note."
    assert result[0]["page"] is None
    path.write_bytes(b"\xff\xfe")
    with pytest.raises(ValueError, match="UTF-8"):
        extract_document(path)


def test_health_checks_qdrant_without_writes(client):
    qdrant = Mock()
    qdrant.count.return_value.count = 5
    with patch("app.main.QdrantClient", return_value=qdrant):
        response = client.get("/health")
    assert response.json()["status"] == "healthy"
    assert response.json()["stored_points"] == 5
    qdrant.create_payload_index.assert_not_called()
    qdrant.create_collection.assert_not_called()
    qdrant.close.assert_called_once()


def test_health_reports_qdrant_outage(client):
    qdrant = Mock()
    qdrant.count.side_effect = RuntimeError("unavailable")
    with patch("app.main.QdrantClient", return_value=qdrant):
        response = client.get("/health")
    assert response.json()["status"] == "degraded"
    assert response.json()["stored_points"] is None
    qdrant.close.assert_called_once()


def test_failed_ingestion_retains_recoverable_state_when_cleanup_fails(client, tmp_path):
    ingestor = Mock()
    ingestor.ingest_document.side_effect = RuntimeError("simulated ingestion failure")
    ingestor.vector_store.delete_document.side_effect = RuntimeError("simulated cleanup failure")
    with patch("app.routes.documents.DocumentIngestor", return_value=ingestor):
        response = client.post("/documents/upload", files={"file": ("synthetic.pdf", b"%PDF-fake", "application/pdf")})
    assert response.status_code == 503
    document_id = response.json()["detail"]["document_id"]
    from app.routes.documents import document_repository
    assert document_repository().get(document_id)["status"] == "cleanup_required"
    assert (tmp_path / "uploads" / f"{document_id}_synthetic.pdf").exists()


def test_document_list_merges_existing_and_persisted_data(client, tmp_path):
    folder = tmp_path / "uploads"
    folder.mkdir()
    (folder / "legacy.pdf").write_bytes(b"old")
    (folder / "new_new.pdf").write_bytes(b"new")
    from app.routes.documents import document_repository
    repo = document_repository()
    repo.create("new", "new.pdf", "new_new.pdf")
    repo.set_status("new", "ready", pages=2, chunks=3)
    store = Mock()
    legacy = Mock(payload={"document_id": "legacy", "filename": "legacy.pdf"})
    new = Mock(payload={"document_id": "new", "filename": "new.pdf"})
    store.client.scroll.return_value = ([legacy, new], None)
    with patch("app.routes.documents.VectorStore", return_value=store):
        results = client.get("/documents").json()["documents"]
    by_id = {result["document_id"]: result for result in results}
    assert by_id["legacy"]["filename"] == "legacy.pdf"
    assert by_id["new"]["status"] == "ready"
    assert by_id["new"]["pages"] == 2


def test_ollama_services_use_central_configuration():
    from app.config import EMBEDDING_MODEL, LLM_MODEL, OLLAMA_URL
    from generation.llm import LLMService
    from ingestion.embedder import Embedder
    assert Embedder().url == f"{OLLAMA_URL}/api/embed"
    assert Embedder().model == EMBEDDING_MODEL
    assert LLMService().url == f"{OLLAMA_URL}/api/chat"
    assert LLMService().model == LLM_MODEL


def test_failed_upload_file_cleanup_is_recoverable(client):
    ingestor = Mock()
    ingestor.ingest_document.side_effect = RuntimeError("ingestion failed")
    with patch("app.routes.documents.DocumentIngestor", return_value=ingestor), patch("pathlib.Path.unlink", side_effect=OSError("file unavailable")):
        response = client.post("/documents/upload", files={"file": ("synthetic.pdf", b"%PDF-fake", "application/pdf")})
    assert response.status_code == 503
    document_id = response.json()["detail"]["document_id"]
    from app.routes.documents import document_repository
    assert document_repository().get(document_id)["status"] == "cleanup_required"
