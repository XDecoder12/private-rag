from qdrant_client import QdrantClient

client = QdrantClient(
    url="http://localhost:6333"
)

print("Qdrant connection successful!")

collections = client.get_collections()

print("Available collections:")
print(collections)