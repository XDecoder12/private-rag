
import re
import pymupdf

from pathlib import Path
from docx import Document

from ingestion.loader import validate_document


# Broad indicators for financial and operational tables.
TABLE_PAGE_PATTERN = re.compile(
    r"\b("
    r"revenue|income|expenditure|profit|loss|"
    r"ebitda|ebidta|pat|pbt|eps|"
    r"assets|liabilities|equity|capital|"
    r"cash flow|dividend|debt|borrowings|"
    r"financial results|financial highlights|"
    r"balance sheet|profit and loss|"
    r"operating margin|net worth|"
    r"production|crude oil|natural gas|"
    r"reserves|sales volume|"
    r"standalone|consolidated|"
    r"ongc\s*\(\s*group\s*\)|"
    r"ongc\s*\(\s*standalone\s*\)"
    r")\b",
    re.IGNORECASE
)


def detect_reporting_scope(text: str):
    standalone = bool(re.search(
        r"ONGC\s*\(\s*Standalone\s*\)",
        text,
        re.IGNORECASE
    ))

    group = bool(re.search(
        r"ONGC\s*\(\s*Group\s*\)",
        text,
        re.IGNORECASE
    ))

    if standalone and not group:
        return "ONGC Standalone"

    if group and not standalone:
        return "ONGC Group"

    return None


def detect_unit(text: str):
    if re.search(r"\bUSD\s+million\b", text, re.IGNORECASE):
        return "USD Million"

    if re.search(r"\bUSD\s+billion\b", text, re.IGNORECASE):
        return "USD Billion"

    if re.search(
        r"(?:₹|`|Rs\.?)\s*crores?|\bin\s+crores?\b",
        text,
        re.IGNORECASE
    ):
        return "INR Crore"

    if re.search(
        r"(?:₹|`|Rs\.?)\s*million|\bin\s+millions?\b|"
        r"\(\s*[`₹]?\s*million\s*\)",
        text,
        re.IGNORECASE
    ):
        return "INR Million"

    return None


def get_positioned_blocks(page):
    positioned_blocks = []

    for block in page.get_text("blocks"):
        x0, y0, x1, y1, block_text = block[:5]

        block_text = block_text.strip()

        if not block_text:
            continue

        positioned_blocks.append({
            "y0": y0,
            "y1": y1,
            "text": block_text
        })

    positioned_blocks.sort(
        key=lambda item: (item["y0"], item["y1"])
    )

    return positioned_blocks


def get_table_metadata(table, positioned_blocks):
    table_top = table.bbox[1]

    reporting_scope = None
    unit = None

    for block in positioned_blocks:
        if block["y1"] > table_top:
            continue

        block_text = block["text"]

        detected_scope = detect_reporting_scope(block_text)

        if detected_scope:
            reporting_scope = detected_scope
            unit = None

        detected_unit = detect_unit(block_text)

        if detected_unit:
            unit = detected_unit

    return {
        "bbox": list(table.bbox),
        "reporting_scope": reporting_scope,
        "unit": unit
    }


def is_table_candidate(text: str) -> bool:
    """Check whether page text suggests useful financial tables."""
    return bool(TABLE_PAGE_PATTERN.search(text))


def extract_pdf(file_path: Path) -> list[dict]:
    pages = []

    total_tables = 0
    candidate_pages = 0

    with pymupdf.open(file_path) as pdf:

        total_pages = len(pdf)

        for page_number, page in enumerate(pdf, start=1):

            # Normal text extraction is still performed on every page.
            text = page.get_text("text").strip()

            tables = []
            table_metadata = []

            # Expensive table detection is restricted to candidate pages.
            if text and is_table_candidate(text):

                candidate_pages += 1
                positioned_blocks = get_positioned_blocks(page)

                try:
                    found_tables = page.find_tables()

                    sorted_tables = sorted(
                        found_tables.tables,
                        key=lambda table: table.bbox[1]
                    )

                    for table in sorted_tables:

                        rows = table.extract()

                        if not rows:
                            continue

                        tables.append(rows)

                        metadata = get_table_metadata(
                            table,
                            positioned_blocks
                        )

                        table_metadata.append(metadata)

                    total_tables += len(tables)

                except Exception as error:
                    print(
                        f"Table extraction warning on page "
                        f"{page_number}: {error}"
                    )

            if text or tables:
                pages.append({
                    "page": page_number,
                    "text": text,
                    "tables": tables,
                    "table_metadata": table_metadata
                })

            if page_number % 50 == 0:
                print(
                    f"Processed {page_number}/{total_pages} pages | "
                    f"Candidate pages: {candidate_pages} | "
                    f"Tables found: {total_tables}",
                    flush=True
                )

    if not pages:
        raise ValueError(
            "No readable text or tables found in PDF. "
            "The document may require OCR."
        )

    print(
        f"\nExtraction complete: {len(pages)} pages, "
        f"{candidate_pages} candidate pages, "
        f"{total_tables} tables."
    )

    return pages


def extract_docx(file_path: Path) -> list[dict]:
    document = Document(file_path)

    paragraphs = []
    tables = []

    for paragraph in document.paragraphs:
        text = paragraph.text.strip()

        if text:
            paragraphs.append(text)

    for table in document.tables:
        rows = []

        for row in table.rows:
            row_data = [
                cell.text.strip()
                for cell in row.cells
            ]

            if any(row_data):
                rows.append(row_data)

        if rows:
            tables.append(rows)

    if not paragraphs and not tables:
        raise ValueError("No readable content found in DOCX.")

    return [{
        "page": None,
        "text": "\n".join(paragraphs),
        "tables": tables,
        "table_metadata": [
            {
                "bbox": None,
                "reporting_scope": None,
                "unit": None
            }
            for _ in tables
        ]
    }]


def extract_document(file_path: str | Path) -> list[dict]:
    path = validate_document(file_path)

    extension = path.suffix.lower()

    if extension == ".pdf":
        return extract_pdf(path)

    if extension == ".docx":
        return extract_docx(path)

    if extension == ".txt":
        try:
            text = path.read_text(encoding="utf-8-sig").strip()
        except UnicodeDecodeError as exc:
            raise ValueError("Text files must use UTF-8 encoding.") from exc
        if not text:
            raise ValueError("No readable content found in text file.")
        return [{"page": None, "text": text, "tables": [], "table_metadata": []}]

    raise ValueError(
        f"Unsupported document format: {extension}"
    )
