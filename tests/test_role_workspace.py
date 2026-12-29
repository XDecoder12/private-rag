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
        assert employee.post("/chat/retrieve",json=query).json()["results"] == []
        for client,role in [(student,"Student/Researcher"),(employee,"Employee")]:
            assert client.post("/access/request?doc=missing").status_code==404
            assert client.get("/access/requests").status_code==403
            question={"question":"example","corpus":"manuals","document_ids":["manual"]}
            assert client.post("/chat/ask",json=question).status_code==403
            for approve in (False, True):
                for _ in range(2):
                    assert client.post("/access/request",params={"doc":"manual"}).is_success
                queue=admin.get("/access/requests").json()
                assert len(queue)==1 and queue[0]["name"]==role and queue[0]["role"]==role
                params={"name":role,"doc":"manual","approve":approve}
                assert client.post("/access/decision",params=params).status_code==403
                assert admin.post("/access/decision",params=params).is_success
                assert admin.post("/access/decision",params=params).status_code==409
                assert bool(client.post("/chat/retrieve",json=query).json()["results"]) == approve
            with patch("app.scoped_chat.LLMService") as llm:
                llm.return_value.generate.return_value="answer"
                retriever.return_value.retrieve.return_value[0]["filename"]="manual.pdf"
                result=client.post("/chat/ask",json=question).json()
                assert [s["document_id"] for s in result["sources"]]==["manual"]
        assert student.post("/chat/retrieve",json={**query,"corpus":"research"}).json()["results"] == []
    assert student.post("/access/logout").is_success
    assert student.get("/access/me").status_code==401

