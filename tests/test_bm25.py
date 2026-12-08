
from qdrant_client import QdrantClient, models


# =============================================
# CONFIGURATION
# =============================================

QDRANT_URL = "http://localhost:6333"

COLLECTION_NAME = "ongc_knowledge_base"

TARGET_DOCUMENT = "ar24-25.pdf"

TOP_K = 10


# =============================================
# CONNECT TO QDRANT
# =============================================

client = QdrantClient(
    url=QDRANT_URL
)


# =============================================
# CREATE BM25 TEXT INDEX
# =============================================

def create_bm25_index():

    client.create_payload_index(
        collection_name=COLLECTION_NAME,
        field_name="text",
        field_schema=models.TextIndexParams(
            type=models.TextIndexType.TEXT,
            tokenizer=models.TokenizerType.WORD,
            lowercase=True,
            scoring=models.TextScoringParams(
                type=models.TextScoringType.BM25
            )
        ),
        wait=True
    )

    print("BM25 text index created successfully!")


# =============================================
# BM25 SEARCH
# =============================================

def search_bm25(query, filename, top_k=10):

    results = client.query_points(
        collection_name=COLLECTION_NAME,

        query=models.TextQuery(
            text=query
        ),

        using="text",

        limit=top_k,

        query_filter=models.Filter(
            must=[
                models.FieldCondition(
                    key="filename",
                    match=models.MatchValue(
                        value=filename
                    )
                )
            ]
        ),

        with_payload=True
    )

    return results.points


# =============================================
# DISPLAY RESULTS
# =============================================

def display_results(results):

    print("\n" + "=" * 65)
    print("BM25 SEARCH RESULTS")
    print("=" * 65)

    print(f"\nTotal results: {len(results)}")

    if not results:
        print("\nNo matching chunks found.")
        return

    for index, point in enumerate(results, start=1):

        payload = point.payload or {}

        print("\n" + "-" * 65)

        print(f"Rank          : {index}")
        print(f"BM25 Score    : {point.score:.4f}")
        print(f"Document      : {payload.get('filename')}")
        print(f"PDF Page      : {payload.get('page')}")
        print(f"Chunk ID      : {payload.get('chunk_id')}")
        print(f"Content Type  : {payload.get('content_type')}")

        print("\nRetrieved Text:")

        text = payload.get("text", "")

        print(text[:1000])

    print("\n" + "=" * 65)


# =============================================
# MAIN
# =============================================

def main():

    print("\nConnecting to Qdrant...")

    if not client.collection_exists(COLLECTION_NAME):
        raise RuntimeError(
            f"Collection '{COLLECTION_NAME}' does not exist."
        )

    print("Qdrant connection successful!")

    # Ensure BM25 index exists
    create_bm25_index()

    # Test query
    query = (
         "currency exchange rate volatility, "
    "global energy market volatility, "
    "fluctuating crude oil and natural gas prices, "
    "project delays, cost overruns, "
    "unpredictable revenue and profitability"
    )

    print("\nSearch Query:")
    print(query)

    print(f"\nRestricting search to: {TARGET_DOCUMENT}")

    results = search_bm25(
        query=query,
        filename=TARGET_DOCUMENT,
        top_k=TOP_K
    )

    display_results(results)


if __name__ == "__main__":
    main()
