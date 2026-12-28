"""Model identifiers shared by the LangChain adapters."""

EMBEDDING_MODEL = "qwen3-embedding:0.6b"
BGE_M3_MODEL = "bge-m3"

COLLECTION_NAME = "ongc_knowledge_base_v2"

BGE_M3_COLLECTION = "ongc_knowledge_base_v2_bge_m3"
MODEL_COLLECTIONS = {EMBEDDING_MODEL: COLLECTION_NAME, BGE_M3_MODEL: BGE_M3_COLLECTION}
