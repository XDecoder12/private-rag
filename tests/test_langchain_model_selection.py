from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
from qdrant_client import models

from app.main import app
from ingestion.langchain.Lembedding import BGE_M3_MODEL, EMBEDDING_MODEL, LangChainEmbedder
from retrieval.langchain import Lvector_store
from retrieval.langchain.Lretriever import LangChainHybridRetriever


def test_query_instruction_is_only_applied_to_qwen():
    vector = [0.1] * 1024
    with patch(
        "ingestion.langchain.Lembedding.OllamaEmbeddings.embed_query",
        return_value=vector,
    ) as embed_query:
        assert LangChainEmbedder().embed_query("Example") == vector
        assert embed_query.call_args.args[0].startswith("Instruct:")
        assert LangChainEmbedder(model=BGE_M3_MODEL).embed_query("Example") == vector
        embed_query.assert_called_with("Example")


def test_read_only_collection_matches_model():
    client = Mock()
    client.get_collection.return_value.config.params.vectors = models.VectorParams(
        size=1024, distance=models.Distance.COSINE
    )
    with patch.object(Lvector_store, "QdrantClient", return_value=client):
        for model, collection in (
            (EMBEDDING_MODEL, Lvector_store.COLLECTION_NAME),
            (BGE_M3_MODEL, Lvector_store.BGE_M3_COLLECTION),
        ):
            store = Lvector_store.LangChainVectorStore(read_only=True, model=model)
            assert store.embedder.model == model
            assert store.collection_name == collection
            client.get_collection.assert_called_with(collection)
        client.create_collection.assert_not_called()
        client.create_payload_index.assert_not_called()


def test_chat_routes_use_bge_store_for_retrieval_and_answers():
    store = Mock()
    store.search.return_value = []
    assert LangChainHybridRetriever.model_fields['store'].annotation is Lvector_store.LangChainVectorStore
    pipeline = Mock()
    pipeline.ask.return_value = {"answer": "Example", "sources": []}
    client = TestClient(app)
    with (
        patch.object(Lvector_store, "LangChainVectorStore", return_value=store) as factory,
        patch("generation.langchain_rag_pipeline.LangChainRAGPipeline", return_value=pipeline) as build,
    ):
        retrieve = client.post("/chat/retrieve", json={
            "pipeline": "langchain_bge_m3", "query": "Example", "mode": "dense"
        })
        assert retrieve.status_code == 200
        factory.assert_called_with(read_only=True, model=BGE_M3_MODEL)
        ask = client.post("/chat/ask", json={"pipeline": "langchain_bge_m3", "question": "Example"})
        assert ask.status_code == 200
        factory.assert_called_with(read_only=True, model=BGE_M3_MODEL)
        build.assert_called_once_with(store=store)
        pipeline.ask.assert_called_once_with(question="Example", top_k=8)
    assert store.client.close.call_count == 2
