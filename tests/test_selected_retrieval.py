from unittest.mock import patch

import numpy as np
import pymupdf
import pytest

from app import access
from app.routes import documents
from retrieval.research.pipeline import ResearchPipeline


@pytest.mark.parametrize("mode", ["dense", "hybrid"])
@pytest.mark.parametrize("pipeline", ["shared", "hardcoded"])
def test_selection_before_and_after_ranking(chat_client, mode, pipeline):
    target = "app.scoped_chat.Retriever" if pipeline == "shared" else "app.chat_pipelines.Retriever"
    with patch(target) as factory:
        retrieve = factory.return_value.retrieve
        retrieve.return_value = [{"document_id": "other"}, {"document_id": "annual"}]
        response = chat_client.post("/chat/retrieve", json={
            "query": "example", "document_ids": ["annual"], "pipeline": pipeline, "mode": mode, "top_k": 1
        })
        assert response.json()["results"] == [{"document_id": "annual"}]
        retrieve.assert_called_once_with(query="example", document_ids=["annual"], mode=mode, top_k=1)


@pytest.mark.parametrize("compact", [True, False])
def test_prompt_and_citations(chat_client, compact):
    with patch("app.chat_pipelines.Retriever") as factory, patch("app.scoped_chat.LLMService") as model:
        factory.return_value.retrieve.return_value = [
            {"document_id": key, "text": key, "filename": key + ".pdf"} for key in ["other", "annual"]
        ]
        generate = model.return_value.generate_brief if compact else model.return_value.generate
        generate.return_value = "supported"
        response = chat_client.post("/chat/ask", json={
            "question": "example", "document_ids": ["annual"], "compact": compact
        })
        assert [s["document_id"] for s in response.json()["sources"]] == ["annual"]
        assert "annual" in generate.call_args.args[1] and "other" not in generate.call_args.args[1]


def test_empty_stale_cross_collection_and_revoked(chat_client):
    chat_client.docs.append({"document_id": "busy", "status": "processing"})
    with patch("app.chat_pipelines.Retriever") as factory, patch("app.scoped_chat.LLMService") as model:
        assert chat_client.post("/chat/retrieve", json={"query":"q", "document_ids":[]}).json()["results"] == []
        assert chat_client.post("/chat/ask", json={"question":"q", "document_ids":[]}).json()["sources"] == []
        for key in ("gone", "paper", "busy"):
            assert chat_client.post("/chat/ask", json={"question":"q", "document_ids":["annual", key]}).status_code == 403
        with access.database() as db:
            db.execute("UPDATE users SET role='Student/Researcher'")
        assert chat_client.post("/chat/retrieve", json={"query":"q", "document_ids":["annual"]}).status_code == 403
        factory.assert_not_called()
        model.assert_not_called()


def test_uploaded_paper_selection_before_embedding(chat_client, tmp_path, monkeypatch):
    monkeypatch.delenv("RESEARCH_PDF_DIR", raising=False)
    repo = documents.document_repository()
    with access.database() as db:
        db.execute("INSERT INTO catalog VALUES('second','research',0)")
    chat_client.docs.append({"document_id":"second", "filename":"second.pdf"})
    for key in ("paper", "second"):
        with pymupdf.open() as pdf:
            pdf.new_page().insert_text((72, 72), key + " evidence")
            pdf.save(tmp_path / (key + ".pdf"))
        repo.create(key, "study.pdf", key + ".pdf")
        repo.set_status(key, "ready")
    with patch.object(ResearchPipeline, "_embed", return_value=np.ones((1, 2))) as embed:
        result = chat_client.post("/chat/retrieve", json={
            "query":"evidence", "corpus":"research", "document_ids":["second"]
        }).json()["results"]
        assert [row["document_id"] for row in result] == ["second"]
        assert "second evidence" in str(embed.call_args_list)
        assert "paper evidence" not in str(embed.call_args_list)


def test_manual_subset(chat_client):
    chat_client.docs.extend([
        {"document_id": "hr", "filename": "HR Manual.pdf"},
        {"document_id": "mm", "filename": "MM Manual.pdf"},
    ])
    with patch("app.scoped_chat.Retriever") as factory:
        factory.return_value.retrieve.return_value = [{"document_id": "hr"}, {"document_id": "mm"}]
        response = chat_client.post("/chat/retrieve", json={
            "query": "policy", "corpus": "manuals", "document_ids": ["mm"]
        })
        assert response.json()["results"] == [{"document_id": "mm"}]
        assert factory.return_value.retrieve.call_args.kwargs["document_ids"] == ["mm"]


@pytest.mark.parametrize("v2,bge", [(True, True), (True, False), (False, True), (False, False)])
def test_pipeline_availability(chat_client, v2, bge):
    indexes = {"ongc_knowledge_base_v2": v2, "ongc_knowledge_base_v2_bge_m3": bge}
    with patch("app.routes.chat.QdrantClient") as factory:
        factory.return_value.collection_exists.side_effect = indexes.__getitem__
        response = chat_client.get("/chat/pipelines")
        missing = response.json()["unavailable"]
        assert ("langchain_v2" in missing) == (not v2)
        assert ("langchain_bge_m3" in missing) == (not bge)
        factory.return_value.close.assert_called_once()


def test_empty_selection_skips_catalog(chat_client):
    with patch("app.scoped_chat.indexed_documents") as catalog:
        response = chat_client.post("/chat/ask", json={"question": "example", "document_ids": []})
        assert response.json()["sources"] == []
        catalog.assert_not_called()


@pytest.mark.parametrize("compact", [True, False])
def test_financial_table_after_cutoff(chat_client, compact):
    header = "Standalone FY 2025-26, INR crore"
    row = "Revenue from operations 12,345.67"
    with patch("app.chat_pipelines.Retriever") as factory, patch("app.scoped_chat.LLMService") as model:
        factory.return_value.retrieve.return_value = [
            {"document_id": key, "filename": key + ".pdf", "text": text, "page": i}
            for i, (key, text) in enumerate([
                ("other", "Revenue from operations 999999"),
                ("annual", "See revenue from operations below"),
                ("annual", header + " " * 1800 + row),
            ])
        ]
        generate = model.return_value.generate_brief if compact else model.return_value.generate
        generate.return_value = "supported"
        response = chat_client.post("/chat/ask", json={
            "question": "What was revenue from operations?", "compact": compact,
            "document_ids": ["annual"]
        })
        context = generate.call_args.args[1]
        assert row in context and header in context and "999999" not in context
        assert response.json()["sources"][0]["page"] == 2


@pytest.mark.parametrize("status, expected", [
    ("Indexed", True), ("ready", True), ("Not indexed", False), ("processing", False)
])
def test_picker_agrees_with_retrieval(chat_client, monkeypatch, status, expected):
    chat_client.docs[0]["status"] = status
    monkeypatch.setattr(documents, "indexed_documents", lambda: {"documents": chat_client.docs})
    rows = chat_client.get("/documents").json()["documents"]
    row = next(item for item in rows if item["document_id"] == "annual")
    assert row["selectable"] is expected
    with patch("app.chat_pipelines.Retriever") as factory:
        factory.return_value.retrieve.return_value = []
        response = chat_client.post("/chat/retrieve", json={"query":"example", "document_ids":["annual"]})
        assert response.status_code == (200 if expected else 403)
        assert factory.called is expected


def test_indexed_source_still_requires_permission(chat_client, monkeypatch):
    with access.database() as db:
        db.execute("UPDATE users SET role='Student/Researcher'")
    chat_client.docs[0]["status"] = "Indexed"
    monkeypatch.setattr(documents, "indexed_documents", lambda: {"documents": chat_client.docs})
    rows = chat_client.get("/documents").json()["documents"]
    assert not any(item["selectable"] for item in rows)
    response = chat_client.post("/chat/ask", json={"question":"example", "document_ids":["annual"]})
    assert response.status_code == 403
