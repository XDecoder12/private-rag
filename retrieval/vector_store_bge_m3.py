from retrieval.vector_store_qwen3 import VectorStore as DenseVectorStore

COLLECTION_NAME = "ongc_bge_m3_hardcoded"


class VectorStore(DenseVectorStore):
    collection_name = COLLECTION_NAME
