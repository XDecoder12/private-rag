
from ingestion.loader import validate_document


def test_loader():

    file_path = "data/uploads/sample.pdf"

    try:
        document = validate_document(file_path)

        print("Document validated successfully!")
        print("File name:", document.name)
        print("File extension:", document.suffix)
        print("File size:", document.stat().st_size, "bytes")

    except Exception as error:
        print("Error:", error)


if __name__ == "__main__":
    test_loader()
