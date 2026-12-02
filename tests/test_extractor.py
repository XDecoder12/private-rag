
from ingestion.extractor import extract_document


def test_extractor():

    file_path = "data/uploads/sample.pdf"

    try:
        pages = extract_document(file_path)

        print("\nExtraction successful!")
        print("Total extracted pages:", len(pages))

        for page in pages:

            print("\nPage:", page["page"])
            print("Text preview:")
            print(page["text"][:300])

    except Exception as error:
        print("Extraction failed:", error)


if __name__ == "__main__":
    test_extractor()
