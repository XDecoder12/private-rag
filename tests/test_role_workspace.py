from unittest.mock import patch
from fastapi.testclient import TestClient
from app import access
from app.main import app

def test_role_workflow(tmp_path, monkeypatch):
    monkeypatch.setattr(access, "DOCUMENT_DB_PATH", tmp_path/"metadata.db")
    with access.database() as db:
        for role in access.ROLES:
            db.execute("INSERT INTO users VALUES(?,?,?,?)",(role,role,b"test",access.digest("testing",b"test")))
    admin, employee, student = [TestClient(app) for _ in access.ROLES]
    assert student.get("/documents").status_code == 401
    assert student.post("/access/login",json={"name":"Employee","role":"Admin","password":"testing"}).status_code == 401
    for client,role in zip((admin,employee,student),access.ROLES):
        assert client.post("/access/login",json={"name":role,"role":role,"password":"testing"}).status_code == 200
    assert employee.delete("/documents/manual").status_code == 403
    assert student.post("/documents/upload",files={"file":("test.txt",b"secret")}).status_code == 403
    docs={"documents":[{"filename":"MMManual.pdf","document_id":"manual"}]}
    with patch("app.scoped_chat.indexed_documents", return_value=docs), patch("app.scoped_chat.Retriever") as retriever:
        retriever.return_value.retrieve.return_value=[{"document_id":"manual","text":"allowed"},{"document_id":"other","text":"restricted"}]
        query={"query":"find","corpus":"manuals"}
        assert student.post("/chat/retrieve",json=query).json()["results"] == []
        assert employee.post("/chat/retrieve",json=query).json()["results"] == [{"document_id":"manual","text":"allowed"}]
        for approve in (False, True):
            assert student.post("/access/request",params={"doc":"manual"}).is_success
            assert admin.get("/access/requests").json()[0]["name"]=="Student/Researcher"
            assert admin.post("/access/decision",params={"name":"Student/Researcher","doc":"manual","approve":approve}).is_success
            assert bool(student.post("/chat/retrieve",json=query).json()["results"]) == approve
        assert student.post("/chat/retrieve",json={**query,"corpus":"research"}).json()["results"] == []
    assert student.post("/access/logout").is_success
    assert student.get("/access/me").status_code==401

