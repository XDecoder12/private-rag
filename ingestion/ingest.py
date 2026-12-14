
import hashlib
import uuid
from pathlib import Path

from qdrant_client import models

from ingestion.loader import SUPPORTED_EXTENSIONS, UPLOAD_DIR, validate_document
from ingestion.extractor import extract_document
from ingestion.chunker import chunk_pages
from ingestion.embedder import Embedder
from retrieval.vector_store import VectorStore


EMBEDDING_BATCH_SIZE = 32


class DocumentIngestor:

    def __init__(self, *, vector_store=None):
        self.embedder = Embedder()
        self.vector_store = VectorStore() if vector_store is None else vector_store

    def generate_document_id(self, file_path: Path) -> str:

        file_hash = hashlib.sha256(
            file_path.read_bytes()
        ).hexdigest()

        unique_string = f"{file_path.name}:{file_hash}"

        return hashlib.sha256(
            unique_string.encode()
        ).hexdigest()

    def generate_embeddings(
        self,
        chunks: list[dict],
        filename: str
    ) -> list[list[float]]:

        texts = [chunk["text"] for chunk in chunks]
        embeddings = []

        total_chunks = len(texts)

        for i in range(0, total_chunks, EMBEDDING_BATCH_SIZE):

            batch = texts[
                i:i + EMBEDDING_BATCH_SIZE
            ]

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
                    match=models.MatchValue(
                        value=document_id
                    )
                )
            ]
        )

        while True:

            records, next_offset = self.vector_store.client.scroll(
                collection_name=self.vector_store.collection_name,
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
                uuid.uuid5(
                    uuid.NAMESPACE_URL,
                    point_key
                )
            )

            point_ids.add(point_id)

        return point_ids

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
            collection_name=self.vector_store.collection_name,
            points_selector=models.PointIdsList(
                points=obsolete_ids
            ),
            wait=True
        )

        print(
            f"Removed {len(obsolete_ids)} obsolete points."
        )

        return len(obsolete_ids)

    def ingest_document(
        self,
        file_path: str | Path,
        document_id: str | None = None,
        filename: str | None = None
    ) -> dict:

        path = validate_document(file_path)
        source_filename = filename if filename is not None else path.name

        print(f"\nProcessing document: {path.name}")

        # Step 1: Generate stable document ID.
        document_id = document_id or self.generate_document_id(path)

        # Step 2: Extract text and tables.
        print("\nExtracting text and tables...")

        pages = extract_document(path)

        print(f"Extracted {len(pages)} pages.")

        # Step 3: Generate text and table chunks.
        print("\nCreating text and table chunks...")

        chunks = chunk_pages(
            pages,
            chunk_size=1000,
            overlap=150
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

        # Step 4: Generate embeddings before changing Qdrant.
        print("\nGenerating embeddings...")

        embeddings = self.generate_embeddings(
            chunks,
            source_filename
        )

        # Step 5: Capture existing points for this document.
        print("\nChecking existing indexed points...")

        existing_ids = self.get_existing_point_ids(
            document_id
        )

        print(
            f"Existing points for this document: "
            f"{len(existing_ids)}"
        )

        # Step 6: Upload new points.
        print("\nUploading new chunks to Qdrant...")

        self.vector_store.add_chunks(
            chunks=chunks,
            embeddings=embeddings,
            document_id=document_id,
            filename=source_filename
        )

        # Step 7: Remove old points not present in new index.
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
            "filename": source_filename,
            "total_pages": len(pages),
            "total_chunks": len(chunks),
            "text_chunks": text_chunks,
            "table_chunks": table_chunks,
            "obsolete_points_removed": removed_count,
            "status": "success"
        }

    def ingest_all_documents(self) -> list[dict]:

        results = []

        files = [
            file for file in UPLOAD_DIR.iterdir()
            if file.is_file()
            and file.suffix.lower() in SUPPORTED_EXTENSIONS
        ]

        for file_path in files:

            try:
                result = self.ingest_document(file_path)
                results.append(result)

            except Exception as error:

                results.append({
                    "filename": file_path.name,
                    "status": "failed",
                    "error": str(error)
                })

        return results


if __name__ == "__main__":

    ingestor = DocumentIngestor()

    print("\nAvailable documents:")

    files = [
        file for file in UPLOAD_DIR.iterdir()
        if file.is_file()
        and file.suffix.lower() in SUPPORTED_EXTENSIONS
    ]

    for file in files:
        print("-", file.name)

    filename = input(
        "\nEnter the exact filename to re-ingest: "
    ).strip()

    target_file = UPLOAD_DIR / filename

    if not target_file.is_file():
        print("\nFile not found. No ingestion performed.")

    else:

        confirmation = input(
            f"\nRe-index {filename}? Type YES to confirm: "
        ).strip()

        if confirmation == "YES":

            try:
                result = ingestor.ingest_document(target_file)

                print("\n========== INGESTION RESULT ==========")
                print(result)

            except Exception as error:
                print("\nINGESTION FAILED")
                print(error)

        else:
            print("\nCancelled. No ingestion performed.")
