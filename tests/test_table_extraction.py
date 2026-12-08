
import pymupdf
from pathlib import Path

from ingestion.chunker import chunk_pages


pdf_path = Path("data/uploads/ar24-25.pdf")

# Only inspect these 5 pages, not the entire annual report.
page_numbers = [393, 395, 598, 599, 675]

print("Opening PDF...")

pages = []

with pymupdf.open(pdf_path) as pdf:

    for page_number in page_numbers:

        if page_number > len(pdf):
            print(f"Skipping missing page: {page_number}")
            continue

        page = pdf[page_number - 1]

        pages.append({
            "page": page_number,
            "text": page.get_text("text").strip(),
            "tables": []
        })

print("Selected pages extracted:", len(pages))

chunks = chunk_pages(
    pages,
    chunk_size=1500,
    overlap=250
)

print("Chunks generated:", len(chunks))

keywords = [
    "revenue from operations",
    "total revenue",
    "total revenues",
    "profit after tax",
    "profit before tax"
]

print("\n========== FINANCIAL RESULTS ==========")

for chunk in chunks:

    text = chunk["text"].lower()

    if any(keyword in text for keyword in keywords):

        print("\n------------------------------")
        print("Page:", chunk["page"])
        print("Chunk ID:", chunk["chunk_id"])
        print(chunk["text"])

print("\n========== TEST COMPLETED ==========")
