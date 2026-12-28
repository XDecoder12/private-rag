import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def chat_client(tmp_path, monkeypatch):
    """Signed-in admin with an isolated catalog and no live vector service."""
    from app import access, scoped_chat
    from app.main import app
    from app.routes import documents
    from app.document_repository import DocumentRepository

    monkeypatch.setattr(access, "DOCUMENT_DB_PATH", tmp_path / "test.db")
    repo = DocumentRepository(tmp_path / "test.db")
    monkeypatch.setattr(documents, "document_repository", lambda: repo)
    monkeypatch.setattr(documents, "UPLOAD_DIR", tmp_path)
    with access.database() as db:
        db.execute("INSERT INTO users VALUES(?,?,?,?)", ("tester", "Admin", b"x", access.digest("testing", b"x")))
        db.execute("INSERT INTO catalog VALUES('paper','research',0)")
    client = TestClient(app)
    assert client.post("/access/login", json={"name":"tester","role":"Admin","password":"testing"}).is_success
    client.docs = [
        {"document_id": key, "filename": key + ".pdf"}
        for key in ("annual", "paper", "other")
    ]
    monkeypatch.setattr(scoped_chat, "indexed_documents", lambda: {"documents": client.docs})
    return client
