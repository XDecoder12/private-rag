
from pathlib import Path
import pymupdf

from ingestion.chunker import chunk_pages


def test_financial_table():

    # Locate the annual report
    matches = list(Path(".").rglob("ar24-25.pdf"))

    if not matches:
        raise FileNotFoundError(
            "ar24-25.pdf not found. Check its location."
        )

    pdf_path = matches[0]

    # PDF page 223 (Python uses zero-based indexing)
    target_page_number = 223

    print("\nPDF:", pdf_path)
    print("Testing PDF page:", target_page_number)

    with pymupdf.open(pdf_path) as pdf:

        if len(pdf) < target_page_number:
            raise ValueError("The PDF has fewer than 223 pages.")

        page = pdf[target_page_number - 1]

        text = page.get_text("text").strip()
        tables = []

        if hasattr(page, "find_tables"):

            try:
                found_tables = page.find_tables()

                for table in found_tables.tables:
                    rows = table.extract()

                    if rows:
                        tables.append(rows)

            except Exception as error:
                print("Table extraction error:", error)

    # Prepare only the selected page
    pages = [{
        "page": target_page_number,
        "text": text,
        "tables": tables
    }]

    chunks = chunk_pages(
        pages,
        chunk_size=1500,
        overlap=250
    )

    print("\n" + "=" * 70)
    print("EXTRACTION RESULTS")
    print("=" * 70)

    print("Number of tables detected:", len(tables))
    print("Total chunks generated:", len(chunks))

    for index, chunk in enumerate(chunks, start=1):

        print("\n" + "-" * 70)
        print("CHUNK:", index)
        print("TYPE:", chunk["content_type"])
        print("PAGE:", chunk["page"])

        if chunk["content_type"] == "table":
            print("TABLE ID:", chunk["table_id"])

        print("\nCONTENT:")
        print(chunk["text"])

    print("\n" + "=" * 70)
    print("TEST COMPLETED")
    print("=" * 70)


if __name__ == "__main__":
    test_financial_table()
