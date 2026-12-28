"""Isolated chat-contract tests for the research adapter."""
import hashlib
from unittest.mock import Mock, patch

import numpy as np
import pymupdf
import pytest

from app import access
from retrieval.research.pipeline import ResearchPipeline


@pytest.fixture
def research_dir(tmp_path, monkeypatch, chat_client):
    folder = tmp_path / "research"
    folder.mkdir()
    for name, text in [
        ("paper.pdf", "Synthetic research paper. The trial temperature was 23 degrees Celsius."),
        ("second.pdf", "A synthetic study examined sandstone porosity."),
    ]:
        with pymupdf.open() as pdf:
            pdf.new_page().insert_text((72, 72), text)
            pdf.save(folder / name)
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((72, 72), "UNRELATED OUTSIDE CORPUS")
        pdf.save(tmp_path / "outside.pdf")
    monkeypatch.setenv("RESEARCH_PDF_DIR", str(folder))
    monkeypatch.setenv("RESEARCH_EMBEDDING_MODEL", "nomic-embed-text")
    with access.database() as db:
        for path in folder.glob("*.pdf"):
            key = hashlib.sha256(path.read_bytes()).hexdigest()
            db.execute("INSERT INTO catalog VALUES(?, 'research', 0)", (key,))
            chat_client.docs.append({"document_id": key, "filename": path.name})
    return folder


def fake_embed(self, inputs):
    vectors = []
    for text in inputs:
        if "temperature" in text.lower():
            vectors.append([1.0, 0.0])
        else:
            vectors.append([0.0, 1.0])
    return np.asarray(vectors, dtype=np.float32)


@pytest.mark.parametrize("mode", ["dense", "hybrid"])
def test_retrieve_research_via_chat(mode, research_dir, chat_client):
    with patch.object(ResearchPipeline, "_embed", fake_embed):
        result = chat_client.post("/chat/retrieve", json={
            "corpus": "research", "pipeline": "hardcoded", "query": "trial temperature",
            "top_k": 2, "mode": mode,
        })
    assert result.status_code == 200
    rows = result.json()["results"]
    assert rows[0]["filename"] == "paper.pdf"
    assert rows[0]["page"] == 1
    assert all(row["filename"] in {"paper.pdf", "second.pdf"} for row in rows)
    assert all("UNRELATED OUTSIDE CORPUS" not in row["text"] for row in rows)


@pytest.mark.parametrize("question,answer", [
    ("What was the trial temperature?", "The trial temperature was 23 degrees Celsius [paper.pdf, PDF page 1]."),
    ("What is the planet's population?", "The answer is not available in the supplied documents."),
])
def test_research_answer_via_chat(question, answer, research_dir, chat_client):
    with patch.object(ResearchPipeline, "_embed", fake_embed), patch(
        "app.scoped_chat.LLMService.generate", return_value=answer
    ) as generate:
        result = chat_client.post("/chat/ask", json={
            "corpus": "research", "pipeline": "hardcoded", "question": question, "top_k": 2,
        })
    assert result.status_code == 200
    assert result.json()["answer"] == answer
    assert result.json()["sources"][0]["filename"] == "paper.pdf"
    assert result.json()["sources"][0]["page"] == 1
    assert "UNRELATED OUTSIDE CORPUS" not in generate.call_args.args[1]


def test_missing_configuration_and_unsupported_mode(monkeypatch, chat_client):
    monkeypatch.delenv("RESEARCH_PDF_DIR", raising=False)
    response = chat_client.post("/chat/retrieve", json={"corpus": "research", "query": "question"})
    assert response.status_code == 503
    assert "RESEARCH_PDF_DIR" in response.json()["detail"]


def test_existing_default_still_uses_ongc(chat_client):
    retriever = Mock()
    retriever.retrieve.return_value = [{"text": "existing ongc result", "document_id": "annual"}]
    with patch("app.chat_pipelines.Retriever", return_value=retriever):
        response = chat_client.post("/chat/retrieve", json={"query": "question"})
    assert response.status_code == 200
    assert response.json()["results"] == [{"text": "existing ongc result", "document_id": "annual"}]
    retriever.retrieve.assert_called_once_with(query="question", top_k=5, mode="hybrid", document_ids=["annual", "other"])


def test_rejects_unsupported_mode_directly(research_dir):
    with pytest.raises(ValueError, match="dense and hybrid"):
        ResearchPipeline().retrieve("question", mode="other")


def test_rejects_unexpected_embedding_dimensions(research_dir):
    response = Mock()
    response.json.return_value = {"embeddings": [[1.0, 0.0]]}
    with patch("requests.Session.post", return_value=response):
        with pytest.raises(RuntimeError, match="dimensions"):
            ResearchPipeline()._embed(["synthetic text"])


def test_hybrid_score_represents_fusion(research_dir):
    with patch.object(ResearchPipeline, "_embed", fake_embed):
        results = ResearchPipeline().retrieve("trial temperature", mode="hybrid")
    assert results[0]["score"] > 0
    assert "dense_score" in results[0]
    assert results[0]["score"] >= results[-1]["score"]


def test_existing_default_answer_still_uses_ongc(chat_client):
    hit = {"document_id": "annual", "filename": "report.pdf", "text": "evidence"}
    with patch("app.chat_pipelines.Retriever") as factory, patch("app.scoped_chat.LLMService") as model:
        factory.return_value.retrieve.return_value = [hit]
        model.return_value.generate.return_value = "ONGC answer"
        response = chat_client.post("/chat/ask", json={"question": "question"})
    assert response.status_code == 200
    assert response.json()["answer"] == "ONGC answer"
    factory.return_value.retrieve.assert_called_once_with(
        query="question", top_k=5, mode="hybrid", document_ids=["annual", "other"]
    )
