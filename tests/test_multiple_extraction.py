
from pathlib import Path
from ingestion.extractor import extract_document
from ingestion.loader import UPLOAD_DIR

def test_multiple_extraction():

    pdf_files = list(UPLOAD_DIR.glob("*.pdf"))

    print(f"\nTotal PDF files found: {len(pdf_files)}")

    for file_path in sorted(pdf_files):

        print("\n" + "=" * 60)
        print(f"DOCUMENT: {file_path.name}")

        try:
            pages = extract_document(file_path)

            total_pages = len(pages)
            total_characters = sum(
                len(page["text"]) for page in pages
            )

            empty_pages = total_pages - sum(
                bool(page["text"].strip()) for page in pages
            )

            print(f"Extracted pages: {total_pages}")
            print(f"Total characters: {total_characters}")
            print(f"Empty extracted pages: {empty_pages}")

            print("\nFirst page preview:")
            print(pages[0]["text"][:500])

            print("\nExtraction successful!")

        except Exception as error:
            print(f"Extraction failed: {error}")


if __name__ == "__main__":
    test_multiple_extraction()
