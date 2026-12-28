
import hashlib
import uuid
from pathlib import Path

from qdrant_client import models

from ingestion.loader import UPLOAD_DIR, validate_document
from ingestion.extractor import extract_document
from ingestion.chunker import chunk_pages
from ingestion.embedder_qwen3 import Embedder
from retrieval.vector_store_qwen3 import VectorStore, COLLECTION_NAME


# =============================================
# CONFIGURATION
# =============================================

EMBEDDING_BATCH_SIZE = 32
CHUNK_SIZE = 1000
CHUNK_OVERLAP = 150

# Already successfully ingested into Qwen3.
COMPLETED_FILES = {
    "ar21-22.pdf"
}


# =============================================
# DOCUMENT INGESTOR
# =============================================

class DocumentIngestor:

    def __init__(self):
        self.embedder = Embedder()
        self.vector_store = VectorStore()

    # -----------------------------------------
    # GENERATE DOCUMENT ID
    # -----------------------------------------

    def generate_document_id(self, file_path: Path) -> str:

        file_hash = hashlib.sha256(
            file_path.read_bytes()
        ).hexdigest()

        unique_string = f"{file_path.name}:{file_hash}"

        return hashlib.sha256(
            unique_string.encode()
        ).hexdigest()

    # -----------------------------------------
    # GENERATE EMBEDDINGS
    # -----------------------------------------

    def generate_embeddings(
        self,
        chunks: list[dict],
        filename: str
    ) -> list[list[float]]:

        texts = [chunk["text"] for chunk in chunks]
        embeddings = []

        total_chunks = len(texts)

        for i in range(0, total_chunks, EMBEDDING_BATCH_SIZE):

            batch = texts[i:i + EMBEDDING_BATCH_SIZE]

            print(
                f"Embedding "
                f"{min(i + EMBEDDING_BATCH_SIZE, total_chunks)}"
                f"/{total_chunks} chunks from {filename}"
            )

            batch_embeddings = self.embedder.embed_texts(batch)

            embeddings.extend(batch_embeddings)

        if len(embeddings) != total_chunks:
            raise RuntimeError(
                "Embedding count does not match chunk count."
            )

        return embeddings

    # -----------------------------------------
    # GET EXISTING POINT IDS
    # -----------------------------------------

    def get_existing_point_ids(
        self,
        document_id: str
    ) -> list[str]:

        existing_ids = []
        offset = None

        query_filter = models.Filter(
            must=[
                models.FieldCondition(
                    key="document_id",
                    match=models.MatchValue(value=document_id)
                )
            ]
        )

        while True:

            records, next_offset = self.vector_store.client.scroll(
                collection_name=COLLECTION_NAME,
                scroll_filter=query_filter,
                limit=256,
                offset=offset,
                with_payload=False,
                with_vectors=False
            )

            existing_ids.extend(
                str(record.id) for record in records
            )

            if next_offset is None:
                break

            offset = next_offset

        return existing_ids

    # -----------------------------------------
    # GENERATE POINT IDS
    # -----------------------------------------

    def get_new_point_ids(
        self,
        chunks: list[dict],
        document_id: str
    ) -> set[str]:

        point_ids = set()

        for chunk in chunks:

            content_type = chunk.get("content_type", "text")
            table_id = chunk.get("table_id")

            point_key = (
                f"{document_id}:"
                f"{content_type}:"
                f"{table_id or 'no_table'}:"
                f"{chunk['chunk_id']}"
            )

            point_id = str(
                uuid.uuid5(uuid.NAMESPACE_URL, point_key)
            )

            point_ids.add(point_id)

        return point_ids

    # -----------------------------------------
    # REMOVE OBSOLETE POINTS
    # -----------------------------------------

    def remove_obsolete_points(
        self,
        existing_ids: list[str],
        new_ids: set[str]
    ) -> int:

        obsolete_ids = [
            point_id
            for point_id in existing_ids
            if point_id not in new_ids
        ]

        if not obsolete_ids:
            print("No obsolete points to remove.")
            return 0

        self.vector_store.client.delete(
            collection_name=COLLECTION_NAME,
            points_selector=models.PointIdsList(
                points=obsolete_ids
            ),
            wait=True
        )

        print(
            f"Removed {len(obsolete_ids)} obsolete points."
        )

        return len(obsolete_ids)

    # -----------------------------------------
    # INGEST SINGLE DOCUMENT
    # -----------------------------------------

    def ingest_document(
        self,
        file_path: str | Path
    ) -> dict:

        path = validate_document(file_path)

        print(f"\nProcessing document: {path.name}")

        document_id = self.generate_document_id(path)

        # Extract document

        print("\nExtracting text and tables...")

        pages = extract_document(path)

        print(f"Extracted {len(pages)} pages.")

        # Chunk document

        print("\nCreating text and table chunks...")

        chunks = chunk_pages(
            pages,
            chunk_size=CHUNK_SIZE,
            overlap=CHUNK_OVERLAP
        )

        text_chunks = sum(
            1 for chunk in chunks
            if chunk.get("content_type") == "text"
        )

        table_chunks = sum(
            1 for chunk in chunks
            if chunk.get("content_type") == "table"
        )

        print(f"Total chunks: {len(chunks)}")
        print(f"Text chunks: {text_chunks}")
        print(f"Table chunks: {table_chunks}")

        if not chunks:
            raise ValueError(
                "No chunks were generated. "
                "Existing indexed data has not been changed."
            )

        # Generate embeddings

        print("\nGenerating Qwen3 embeddings...")

        embeddings = self.generate_embeddings(
            chunks,
            path.name
        )

        # Check existing points

        print("\nChecking existing indexed points...")

        existing_ids = self.get_existing_point_ids(
            document_id
        )

        print(
            f"Existing points for this document: "
            f"{len(existing_ids)}"
        )

        # Upload chunks

        print("\nUploading chunks to Qdrant...")

        self.vector_store.add_chunks(
            chunks=chunks,
            embeddings=embeddings,
            document_id=document_id,
            filename=path.name
        )

        # Remove obsolete points

        new_ids = self.get_new_point_ids(
            chunks,
            document_id
        )

        print("\nRemoving obsolete chunks...")

        removed_count = self.remove_obsolete_points(
            existing_ids,
            new_ids
        )

        return {
            "document_id": document_id,
            "filename": path.name,
            "total_pages": len(pages),
            "total_chunks": len(chunks),
            "text_chunks": text_chunks,
            "table_chunks": table_chunks,
            "obsolete_points_removed": removed_count,
            "status": "success"
        }


# =============================================
# AUTOMATIC INGESTION OF ALL DOCUMENTS
# =============================================

if __name__ == "__main__":

    ingestor = DocumentIngestor()

    print("\n" + "=" * 60)
    print("       QWEN3 AUTOMATIC DOCUMENT INGESTION")
    print("=" * 60)

    print(f"\nCollection: {COLLECTION_NAME}")
    print("Embedding model: qwen3-embedding:0.6b")
    print("Vector dimensions: 1024")
    print(f"Chunk size: {CHUNK_SIZE}")
    print(f"Chunk overlap: {CHUNK_OVERLAP}")
    print(f"Embedding batch size: {EMBEDDING_BATCH_SIZE}")

    # Find documents

    files = sorted([
        file for file in UPLOAD_DIR.iterdir()
        if file.is_file()
        and file.suffix.lower() in {".pdf", ".docx"}
    ])

    if not files:
        print("\nNo documents found in upload directory.")
        raise SystemExit(1)

    print("\nAvailable documents:")

    for file in files:
        status = (
            "ALREADY COMPLETED"
            if file.name in COMPLETED_FILES
            else "PENDING"
        )

        print(f"- {file.name} [{status}]")

    # Confirmation

    confirmation = input(
        "\nStart automatic ingestion? Type YES: "
    ).strip()

    if confirmation != "YES":
        print("\nIngestion cancelled.")
        raise SystemExit(0)

    # Process documents

    results = []

    for index, file_path in enumerate(files, start=1):

        print("\n" + "=" * 60)
        print(
            f"DOCUMENT {index}/{len(files)}: "
            f"{file_path.name}"
        )
        print("=" * 60)

        # Skip already completed document

        if file_path.name in COMPLETED_FILES:

            print("\nDocument already ingested.")
            print("Skipping...")

            results.append({
                "filename": file_path.name,
                "status": "skipped"
            })

            continue

        try:

            result = ingestor.ingest_document(file_path)

            results.append(result)

            print(
                f"\nSuccessfully completed: "
                f"{file_path.name}"
            )

        except KeyboardInterrupt:

            print("\n\nIngestion interrupted by user.")

            raise SystemExit(1)

        except Exception as error:

            print(
                f"\nFAILED: {file_path.name}"
            )

            print(f"Error: {error}")

            results.append({
                "filename": file_path.name,
                "status": "failed",
                "error": str(error)
            })

            print("\nContinuing with the next document...")

            continue

    # =========================================
    # FINAL SUMMARY
    # =========================================

    print("\n\n" + "=" * 60)
    print("             FINAL INGESTION SUMMARY")
    print("=" * 60)

    for result in results:

        print("\n", result)

    successful = sum(
        1 for result in results
        if result.get("status") == "success"
    )

    skipped = sum(
        1 for result in results
        if result.get("status") == "skipped"
    )

    failed = sum(
        1 for result in results
        if result.get("status") == "failed"
    )

    total_chunks = sum(
        result.get("total_chunks", 0)
        for result in results
    )

    print("\n" + "-" * 60)

    print(f"Successfully ingested: {successful}")
    print(f"Skipped: {skipped}")
    print(f"Failed: {failed}")
    print(f"New chunks processed: {total_chunks}")

    print("\nAutomatic Qwen3 ingestion finished.")
    print("=" * 60)
