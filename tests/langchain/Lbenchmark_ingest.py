
from qdrant_client import QdrantClient, models
from ingestion.langchain.Lnomic_embedding import NomicLangChainEmbedder


# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

QDRANT_URL = "http://localhost:6333"

SOURCE_COLLECTION = "ongc_knowledge_base_v2"

BASELINE_COLLECTION = "ongc_nomic_baseline"

PREFIXED_COLLECTION = "ongc_nomic_prefixed"

VECTOR_SIZE = 768

BATCH_SIZE = 32


# --------------------------------------------------
# INITIALIZATION
# --------------------------------------------------

client = QdrantClient(
    url=QDRANT_URL,
    timeout=120
)

baseline_embedder = NomicLangChainEmbedder(
    use_prefixes=False
)

prefixed_embedder = NomicLangChainEmbedder(
    use_prefixes=True
)


# --------------------------------------------------
# COLLECTION SETUP
# --------------------------------------------------

def create_collection(collection_name):

    if client.collection_exists(collection_name):

        info = client.get_collection(collection_name)

        existing_size = info.config.params.vectors.size

        if existing_size != VECTOR_SIZE:
            raise ValueError(
                f"{collection_name} has {existing_size} dimensions. "
                f"Expected {VECTOR_SIZE}."
            )

        print(f"[EXISTS] {collection_name}")

    else:

        client.create_collection(
            collection_name=collection_name,
            vectors_config=models.VectorParams(
                size=VECTOR_SIZE,
                distance=models.Distance.COSINE
            ),
            on_disk_payload=True
        )

        print(f"[CREATED] {collection_name}")


# --------------------------------------------------
# EMBEDDING AND UPLOADING
# --------------------------------------------------

def process_batch(points, batch_number):

    texts = []
    point_ids = []
    payloads = []

    for point in points:

        payload = point.payload or {}
        text = payload.get("text", "")

        if not isinstance(text, str) or not text.strip():
            raise ValueError(
                f"Empty text found in source point: {point.id}"
            )

        texts.append(text)
        point_ids.append(point.id)
        payloads.append(payload)

    # Generate baseline Nomic embeddings
    baseline_vectors = baseline_embedder.embed_documents(
        texts
    )

    # Generate prefixed Nomic embeddings
    prefixed_vectors = prefixed_embedder.embed_documents(
        texts
    )

    baseline_points = []
    prefixed_points = []

    for i in range(len(points)):

        baseline_points.append(
            models.PointStruct(
                id=point_ids[i],
                vector=baseline_vectors[i],
                payload=payloads[i]
            )
        )

        prefixed_points.append(
            models.PointStruct(
                id=point_ids[i],
                vector=prefixed_vectors[i],
                payload=payloads[i]
            )
        )

    # Upload baseline vectors
    client.upsert(
        collection_name=BASELINE_COLLECTION,
        points=baseline_points,
        wait=True
    )

    # Upload prefixed vectors
    client.upsert(
        collection_name=PREFIXED_COLLECTION,
        points=prefixed_points,
        wait=True
    )

    print(
        f"[BATCH {batch_number}] "
        f"Processed {len(points)} chunks successfully."
    )


# --------------------------------------------------
# MAIN INGESTION
# --------------------------------------------------

def main():

    print("\n" + "=" * 65)
    print("ONGC NOMIC EMBEDDING BENCHMARK INGESTION")
    print("=" * 65)

    print("\nSource collection:", SOURCE_COLLECTION)

    source_info = client.get_collection(
        SOURCE_COLLECTION
    )

    expected_points = source_info.points_count

    print("Source points:", expected_points)

    # Create two independent collections
    create_collection(BASELINE_COLLECTION)
    create_collection(PREFIXED_COLLECTION)

    print("\nStarting embedding process...")

    offset = None
    processed = 0
    batch_number = 0

    while True:

        points, next_offset = client.scroll(
            collection_name=SOURCE_COLLECTION,
            limit=BATCH_SIZE,
            offset=offset,
            with_payload=True,
            with_vectors=False
        )

        if not points:
            break

        batch_number += 1

        process_batch(
            points,
            batch_number
        )

        processed += len(points)

        print(
            f"Progress: {processed}/{expected_points}"
        )

        if next_offset is None:
            break

        offset = next_offset

    print("\n" + "=" * 65)
    print("INGESTION COMPLETED")
    print("=" * 65)

    for collection_name in [
        BASELINE_COLLECTION,
        PREFIXED_COLLECTION
    ]:

        info = client.get_collection(collection_name)

        print("\nCollection:", collection_name)
        print("Points:", info.points_count)
        print("Status:", info.status)

    print("\nOriginal V1 and V2 collections remain untouched.")


# --------------------------------------------------
# EXECUTION
# --------------------------------------------------

if __name__ == "__main__":

    try:
        main()

    finally:
        client.close()
