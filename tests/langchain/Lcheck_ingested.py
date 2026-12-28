
from collections import defaultdict
from qdrant_client import QdrantClient

QDRANT_URL = "http://localhost:6333"
COLLECTION_NAME = "ongc_knowledge_base_v2"
BATCH_SIZE = 256

client = QdrantClient(url=QDRANT_URL, timeout=120)

print("\n" + "=" * 65)
print("ONGC RAG V2 - INGESTED DOCUMENT INVENTORY")
print("=" * 65)

documents = defaultdict(lambda: {
    "total_chunks": 0,
    "text_chunks": 0,
    "table_chunks": 0,
    "pages": set()
})

offset = None
total_points = 0

while True:

    points, next_offset = client.scroll(
        collection_name=COLLECTION_NAME,
        limit=BATCH_SIZE,
        offset=offset,
        with_payload=True,
        with_vectors=False
    )

    if not points:
        break

    for point in points:

        payload = point.payload or {}
        metadata = payload.get("metadata", {})

        filename = metadata.get("filename", "Unknown")
        document_id = metadata.get("document_id", "Unknown")
        content_type = metadata.get("content_type")
        page = metadata.get("page")

        key = (filename, document_id)

        documents[key]["total_chunks"] += 1
        total_points += 1

        if content_type == "text":
            documents[key]["text_chunks"] += 1

        elif content_type == "table":
            documents[key]["table_chunks"] += 1

        if page is not None:
            documents[key]["pages"].add(page)

    if next_offset is None:
        break

    offset = next_offset

print(f"\nCollection: {COLLECTION_NAME}")
print(f"Total points: {total_points}")
print(f"Distinct documents: {len(documents)}")

print("\n" + "-" * 65)

for index, ((filename, document_id), stats) in enumerate(
    sorted(documents.items()), start=1
):

    print(f"\nDOCUMENT {index}: {filename}")
    print("-" * 45)
    print("Document ID:", document_id)
    print("Total chunks:", stats["total_chunks"])
    print("Text chunks:", stats["text_chunks"])
    print("Table chunks:", stats["table_chunks"])
    print("Distinct pages:", len(stats["pages"]))

print("\n" + "=" * 65)
print("INVENTORY COMPLETE")
print("=" * 65)

client.close()
