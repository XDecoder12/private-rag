
from pathlib import Path
import pymupdf

from ingestion.extractor import (
    get_positioned_blocks,
    get_table_metadata
)

from ingestion.chunker import chunk_pages


# =============================================
# CONFIGURATION
# =============================================

PDF_PATH = Path("Data/uploads/ar24-25.pdf")
TARGET_PAGE = 223


# =============================================
# EXTRACT ONLY THE REQUIRED PAGE
# =============================================

print("\nOpening annual report...")

with pymupdf.open(PDF_PATH) as pdf:

    page = pdf[TARGET_PAGE - 1]

    print("Page loaded:", TARGET_PAGE)

    page_text = page.get_text("text").strip()

    positioned_blocks = get_positioned_blocks(page)

    print("\nExtracting tables...")

    found_tables = page.find_tables()

    sorted_tables = sorted(
        found_tables.tables,
        key=lambda table: table.bbox[1]
    )

    tables = []
    metadata = []

    for table in sorted_tables:

        rows = table.extract()

        if not rows:
            continue

        tables.append(rows)

        table_info = get_table_metadata(
            table,
            positioned_blocks
        )

        metadata.append(table_info)


# =============================================
# PASS DATA TO CHUNKER
# =============================================

page_data = [{
    "page": TARGET_PAGE,
    "text": page_text,
    "tables": tables,
    "table_metadata": metadata
}]

chunks = chunk_pages(page_data)


# =============================================
# DISPLAY RESULTS
# =============================================

print("\n" + "=" * 65)
print("TABLE METADATA TEST RESULTS")
print("=" * 65)

table_chunks = [
    chunk for chunk in chunks
    if chunk["content_type"] == "table"
]

for chunk in table_chunks:

    print("\n" + "-" * 55)

    print("Table ID:", chunk["table_id"])
    print("Page:", chunk["page"])
    print("Reporting Scope:", chunk["reporting_scope"])
    print("Unit:", chunk["unit"])
    print("Bounding Box:", chunk["bbox"])

    print("\nExtracted Content:")

    print(
        "\n".join(chunk["text"].splitlines()[:8])
    )


# =============================================
# SUMMARY
# =============================================

print("\n" + "=" * 65)
print("SUMMARY")
print("=" * 65)

print("Total tables extracted:", len(tables))
print("Total table chunks:", len(table_chunks))
print("Total chunks:", len(chunks))

print("\nScope mapping:")

for chunk in table_chunks:

    print(
        chunk["table_id"],
        "->",
        chunk["reporting_scope"],
        "|",
        chunk["unit"]
    )
