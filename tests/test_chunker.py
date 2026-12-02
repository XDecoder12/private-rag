
from ingestion.extractor import extract_document
from ingestion.chunker import chunk_pages


def test_chunker():

    file_path = "data/uploads/sample.pdf"

    # Extract document
    pages = extract_document(file_path)

    # Generate chunks
    chunks = chunk_pages(
        pages,
        chunk_size=1000,
        overlap=150
    )

    print("\nChunking successful!")
    print("Total pages:", len(pages))
    print("Total chunks:", len(chunks))

    for chunk in chunks[:3]:

        print("\nChunk ID:", chunk["chunk_id"])
        print("Page:", chunk["page"])
        print("Text:", chunk["text"][:200])


if __name__ == "__main__":
    test_chunker()
