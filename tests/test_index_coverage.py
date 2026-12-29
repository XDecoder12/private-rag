from unittest.mock import Mock, patch

import pytest

from app.index_coverage import admin_options, viewer_pipeline


def test_options_require_real_chunks_for_each_source():
    client = Mock()
    client.scroll.side_effect = [([1], None), ([], None)]
    docs = [
        {"document_id": key, "corpus": corpus, "chunk_count": count}
        for key, corpus, count in [("report", "annual", 3), ("manual", "manuals", 2),
                                   ("paper", "research", 2), ("empty", "annual", 0)]
    ]
    assert admin_options(docs, client) == {
        "report": ["shared", "langchain_bge_m3"], "manual": ["shared"], "paper": ["shared"]}


@pytest.mark.parametrize("role", ["Employee", "Student/Researcher"])
def test_viewer_bge_default_after_permissions(chat_client, role):
    from app import access
    with access.database() as db:
        db.execute("UPDATE users SET role=?", (role,))
        db.execute("INSERT INTO catalog VALUES('annual','annual',1)")
    with patch("app.index_coverage.QdrantClient") as factory, patch("app.scoped_chat.resolve_pipeline") as resolve:
        factory.return_value.scroll.return_value = ([1], None)
        resolve.return_value.retrieve.return_value = []
        payload = {"query": "example", "document_ids": ["annual"]}
        assert chat_client.post("/chat/retrieve", json=payload).status_code == 200
        resolve.assert_called_once_with("ongc", "langchain_bge_m3")
        assert chat_client.post("/chat/retrieve", json=dict(payload, pipeline="shared")).status_code == 403


def test_partial_index_falls_back_for_whole_selection():
    with patch("app.index_coverage.QdrantClient") as factory:
        factory.return_value.scroll.side_effect = [([1], None), ([], None)]
        assert viewer_pipeline("annual", {"old", "new"}) == "shared"
        assert viewer_pipeline("manuals", {"manual"}) == "shared"
        assert viewer_pipeline("research", {"paper"}) == "shared"
        factory.assert_called_once()
