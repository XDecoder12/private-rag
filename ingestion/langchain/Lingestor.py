
import argparse
import hashlib
from pathlib import Path

from qdrant_client import models

from ingestion.loader import validate_document
from ingestion.extractor import extract_document

from ingestion.langchain.Ldocument_loader import LangChainDocumentLoader

from ingestion.langchain.Lembedding import EMBEDDING_MODEL
from retrieval.langchain.Lvector_store import MODEL_COLLECTIONS, LangChainVectorStore


# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

UPLOAD_BATCH_SIZE = 32
DELETE_BATCH_SIZE = 100


# --------------------------------------------------
# LANGCHAIN DOCUMENT INGESTOR
# --------------------------------------------------

class LangChainDocumentIngestor:

    def __init__(self, *, model=EMBEDDING_MODEL):

        print("\nInitializing LangChain Document Ingestor...")

        self.document_loader = LangChainDocumentLoader()

        self.vector_store = LangChainVectorStore(model=model)

        print("[SUCCESS] Document ingestor initialized.")

    # --------------------------------------------------
    # DOCUMENT ID GENERATION
    # --------------------------------------------------

    @staticmethod
    def generate_document_id(file_path: str | Path) -> str:

        file_path = Path(file_path)

        if not file_path.is_file():
            raise FileNotFoundError(
                f"Document not found: {file_path}"
            )

        sha256 = hashlib.sha256()

        with file_path.open("rb") as file:

            for block in iter(
                lambda: file.read(1024 * 1024),
                b""
            ):
                sha256.update(block)

        file_hash = sha256.hexdigest()

        document_key = f"{file_path.name}:{file_hash}"

        return hashlib.sha256(
            document_key.encode("utf-8")
        ).hexdigest()

    # --------------------------------------------------
    # DOCUMENT VALIDATION AND EXTRACTION
    # --------------------------------------------------

    def extract_pages(self, file_path: Path) -> list[dict]:

        print("\n[1/7] Validating document...")

        # Validation raises an exception if the file is invalid.
        validate_document(file_path)

        print("[SUCCESS] Document validated.")

        print("\n[2/7] Extracting document content...")

        pages = extract_document(file_path)

        if not pages:
            raise ValueError(
                "No pages or content extracted from document."
            )

        print(
            f"[SUCCESS] Extracted {len(pages)} page records."
        )

        return pages

    # --------------------------------------------------
    # DOCUMENT PROCESSING
    # --------------------------------------------------

    def process_pages(
        self,
        pages: list[dict],
        document_id: str,
        filename: str
    ) -> list:

        print("\n[3/7] Processing document with LangChain...")

        documents = self.document_loader.process_pages(pages)

        if not documents:
            raise ValueError(
                "No chunks generated. "
                "Existing document data will not be modified."
            )

        # Add document-level metadata to every chunk.
        for document in documents:

            document.metadata["document_id"] = document_id

            document.metadata["filename"] = filename

        text_chunks = sum(
            1 for document in documents
            if document.metadata.get("content_type") == "text"
        )

        table_chunks = sum(
            1 for document in documents
            if document.metadata.get("content_type") == "table"
        )

        print(f"[SUCCESS] Generated {len(documents)} chunks.")

        print(f"Text chunks: {text_chunks}")
        print(f"Table chunks: {table_chunks}")

        return documents

    # --------------------------------------------------
    # DETERMINISTIC POINT IDS
    # --------------------------------------------------

    def generate_point_ids(self, documents: list) -> list[str]:

        point_ids = []

        for document in documents:

            point_id = self.vector_store.generate_point_id(
                document_id=document.metadata["document_id"],
                metadata=document.metadata
            )

            point_ids.append(point_id)

        if len(set(point_ids)) != len(point_ids):
            raise ValueError(
                "Duplicate point IDs generated."
            )

        return point_ids

    # --------------------------------------------------
    # REMOVE OBSOLETE POINTS
    # --------------------------------------------------

    def remove_obsolete_points(
        self,
        existing_ids: set[str],
        new_ids: set[str]
    ) -> int:

        obsolete_ids = list(existing_ids - new_ids)

        if not obsolete_ids:

            print("\nNo obsolete chunks to remove.")

            return 0

        print(
            f"\n[7/7] Removing {len(obsolete_ids)} obsolete chunks..."
        )

        deleted_count = 0

        for start in range(
            0,
            len(obsolete_ids),
            DELETE_BATCH_SIZE
        ):

            batch_ids = obsolete_ids[
                start:start + DELETE_BATCH_SIZE
            ]

            self.vector_store.client.delete(
                collection_name=self.vector_store.collection_name,
                points_selector=models.PointIdsList(
                    points=batch_ids
                ),
                wait=True
            )

            deleted_count += len(batch_ids)

            print(
                f"[DELETE] {deleted_count}/{len(obsolete_ids)}"
            )

        print("[SUCCESS] Obsolete chunks removed.")

        return deleted_count

    # --------------------------------------------------
    # INGEST DOCUMENT
    # --------------------------------------------------

    def ingest_document(
        self,
        file_path: str | Path
    ) -> dict:

        file_path = Path(file_path)

        if not file_path.is_file():
            raise FileNotFoundError(
                f"Document not found: {file_path}"
            )

        filename = file_path.name

        print("\n" + "=" * 60)
        print("ONGC LANGCHAIN DOCUMENT INGESTION")
        print("=" * 60)

        print(f"Filename: {filename}")
        print(f"Collection: {self.vector_store.collection_name}")

        # Step 1: Generate document ID.

        print("\nGenerating document ID...")

        document_id = self.generate_document_id(file_path)

        print(f"Document ID: {document_id}")

        # Step 2: Validate and extract.

        pages = self.extract_pages(file_path)

        # Step 3: Process pages into LangChain Documents.

        documents = self.process_pages(
            pages=pages,
            document_id=document_id,
            filename=filename
        )

        # Step 4: Generate deterministic IDs.

        print("\n[4/7] Generating deterministic point IDs...")

        point_ids = self.generate_point_ids(documents)

        new_ids = set(point_ids)

        print(
            f"[SUCCESS] Generated {len(point_ids)} unique point IDs."
        )

        # Step 5: Get existing points for this document.

        print("\n[5/7] Checking existing document records...")

        existing_ids = set(
            self.vector_store.get_document_point_ids(
                document_id=document_id
            )
        )

        print(
            f"Existing chunks: {len(existing_ids)}"
        )

        # Step 6: Upload documents through LangChain.

        print("\n[6/7] Uploading documents to Qdrant V2...")

        uploaded_ids = self.vector_store.add_documents(
            documents=documents,
            ids=point_ids,
            batch_size=UPLOAD_BATCH_SIZE
        )

        print(
            f"Upload operation returned {len(uploaded_ids)} IDs."
        )

        # Verify the uploaded points before deleting anything.

        print("\nVerifying uploaded records...")

        stored_ids = set(
            self.vector_store.get_document_point_ids(
                document_id=document_id
            )
        )

        missing_ids = new_ids - stored_ids

        if missing_ids:

            raise RuntimeError(
                f"Upload verification failed: "
                f"{len(missing_ids)} chunks are missing. "
                "Obsolete chunks have not been deleted."
            )

        print(
            f"[SUCCESS] Verified all {len(new_ids)} expected chunks."
        )

        # Step 7: Remove obsolete points only after verification.

        deleted_count = self.remove_obsolete_points(
            existing_ids=existing_ids,
            new_ids=new_ids
        )

        # Final statistics.

        text_chunks = sum(
            1 for document in documents
            if document.metadata.get("content_type") == "text"
        )

        table_chunks = sum(
            1 for document in documents
            if document.metadata.get("content_type") == "table"
        )

        result = {
            "status": "success",
            "filename": filename,
            "document_id": document_id,
            "total_pages": len(pages),
            "total_chunks": len(documents),
            "text_chunks": text_chunks,
            "table_chunks": table_chunks,
            "uploaded_chunks": len(new_ids),
            "deleted_obsolete_chunks": deleted_count,
            "collection": self.vector_store.collection_name
        }

        print("\n" + "=" * 60)
        print("DOCUMENT INGESTION COMPLETED")
        print("=" * 60)

        for key, value in result.items():
            print(f"{key}: {value}")

        return result


# --------------------------------------------------
# TERMINAL EXECUTION
# --------------------------------------------------

if __name__ == "__main__":

    parser = argparse.ArgumentParser(description="Index annual reports for a LangChain embedding model.")
    parser.add_argument("--model", choices=MODEL_COLLECTIONS, default=EMBEDDING_MODEL)
    parser.add_argument("documents", type=Path, nargs="*")
    args = parser.parse_args()

    try:

        ingestor = LangChainDocumentIngestor(model=args.model)
        if args.documents:
            for path in args.documents:
                ingestor.ingest_document(path)
            raise SystemExit(0)

        print("\nONGC V2 DOCUMENT INGESTION")
        print("Enter 'exit' to stop.")

        while True:

            file_input = input(
                "\nEnter document path: "
            ).strip().strip('"')

            if file_input.lower() == "exit":

                print("\nExiting ingestion system.")

                break

            if not file_input:

                print("Please enter a valid file path.")

                continue

            try:

                result = ingestor.ingest_document(
                    file_input
                )

                print("\nIngestion result:")
                print(result)

            except Exception as e:

                print("\n[INGESTION ERROR]")

                print(type(e).__name__)
                print(str(e))

                print(
                    "\nThis document ingestion did not complete successfully."
                )

    except Exception as e:

        print("\n[INITIALIZATION ERROR]")

        print(type(e).__name__)
        print(str(e))

        raise
