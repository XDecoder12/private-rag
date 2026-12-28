from unittest.mock import Mock, patch


from qdrant_client import models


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


def test_chat_routes_use_bge_store_for_retrieval_and_answers(chat_client):
    store = Mock()
    store.search.return_value = []
    assert LangChainHybridRetriever.model_fields['store'].annotation is Lvector_store.LangChainVectorStore
    settings = {"pipeline": "langchain_bge_m3", "document_ids": ["annual"]}
    with (
        patch.object(Lvector_store, "LangChainVectorStore", return_value=store) as factory,
        patch("retrieval.langchain.Lretriever.LangChainHybridRetriever") as hybrid,
        patch("app.scoped_chat.LLMService") as model,
    ):
        retrieve = chat_client.post("/chat/retrieve", json={**settings, "query": "Example", "mode": "dense"})
        assert retrieve.status_code == 200
        factory.assert_called_with(read_only=True, model=BGE_M3_MODEL)
        store.search.assert_called_once_with("Example", top_k=5, filters={"document_id": ["annual"]})
        hybrid.return_value.invoke.return_value = [
            Mock(metadata={"document_id": "annual", "filename": "example.pdf"}, page_content="test passage")
        ]
        model.return_value.generate.return_value = "Example"
        ask = chat_client.post("/chat/ask", json={**settings, "question": "Example"})
        assert ask.json()["answer"] == "Example"
        factory.assert_called_with(read_only=True, model=BGE_M3_MODEL)
        hybrid.assert_called_once_with(store=store, top_k=5, document_ids=["annual"])
    assert store.client.close.call_count == 2
