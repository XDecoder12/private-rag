
from qdrant_client import QdrantClient, models

QDRANT_URL = "http://localhost:6333"
COLLECTION_NAME = "ongc_knowledge_base_v2"

client = QdrantClient(url=QDRANT_URL, timeout=120)

# Remove only the existing text payload index.
# This does NOT delete documents or vectors.
client.delete_payload_index(
    collection_name=COLLECTION_NAME,
    field_name="text",
    wait=True
)

# Recreate the text index with BM25 scoring.
client.create_payload_index(
    collection_name=COLLECTION_NAME,
    field_name="text",
    field_schema=models.TextIndexParams(
        type=models.TextIndexType.TEXT,
        tokenizer=models.TokenizerType.WORD,
        lowercase=True,
        min_token_len=2,
        max_token_len=20,
        scoring=models.TextScoringParams(
            type=models.TextScoringType.BM25
        )
    ),
    wait=True
)

print("[SUCCESS] Text index recreated with BM25 scoring.")

info = client.get_collection(COLLECTION_NAME)

print("Collection:", COLLECTION_NAME)
print("Points:", info.points_count)
print("Status:", info.status)
