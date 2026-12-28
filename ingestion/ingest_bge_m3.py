"""Embed the verified hardcoded annual-report chunks into BGE-M3."""
from qdrant_client import models

from ingestion.embedder_bge_m3 import Embedder
from retrieval.vector_store_bge_m3 import COLLECTION_NAME, VectorStore
from retrieval.vector_store_qwen3 import COLLECTION_NAME as SOURCE_COLLECTION

REPORTS = [f"ar{year}-{year + 1}.pdf" for year in range(21, 26)]
EXPECTED_COUNT = 20_605
BATCH_SIZE = 32


def main():
    embedder = Embedder()
    embedder.embed_query("ONGC annual report")
    store = VectorStore()
    client = store.client
    report_filter = models.Filter(must=[models.FieldCondition(
        key="filename", match=models.MatchAny(any=REPORTS)
    )])
    source_count = client.count(SOURCE_COLLECTION, count_filter=report_filter, exact=True).count
    if source_count != EXPECTED_COUNT:
        raise RuntimeError(f"Expected {EXPECTED_COUNT} source chunks, found {source_count}")

    offset = None
    processed = 0
    while True:
        records, offset = client.scroll(
            SOURCE_COLLECTION, scroll_filter=report_filter, limit=256,
            offset=offset, with_payload=True, with_vectors=False
        )
        existing = client.retrieve(
            COLLECTION_NAME, ids=[record.id for record in records],
            with_payload=True, with_vectors=False
        )
        existing_payloads = {record.id: record.payload for record in existing}
        pending = [record for record in records
                   if existing_payloads.get(record.id) != record.payload]
        for start in range(0, len(pending), BATCH_SIZE):
            batch = pending[start:start + BATCH_SIZE]
            vectors = embedder.embed_texts([record.payload["text"] for record in batch])
            client.upsert(COLLECTION_NAME, points=[
                models.PointStruct(id=record.id, vector=vector, payload=record.payload)
                for record, vector in zip(batch, vectors)
            ], wait=True)
        processed += len(records)
        print(f"Verified or embedded {processed:,}/{source_count:,} chunks", flush=True)
        if offset is None:
            break

    vector_filter = models.Filter(must=[*report_filter.must, models.HasVectorCondition(has_vector="")])
    total = client.count(COLLECTION_NAME, exact=True).count
    vectors = client.count(COLLECTION_NAME, count_filter=vector_filter, exact=True).count
    if (processed, total, vectors) != (source_count, source_count, source_count):
        raise RuntimeError(f"Verification failed: processed={processed}, points={total}, vectors={vectors}")
    print(f"Ready: {vectors:,} BGE-M3 chunks with matching IDs and payloads.")


if __name__ == "__main__":
    main()
