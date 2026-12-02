
import fitz
from pathlib import Path
from docx import Document

from ingestion.loader import validate_document


def extract_pdf(file_path: Path) -> list[dict]:
    """
    Extract text from a PDF, preserving page numbers.
    """

    pages = []

    with fitz.open(file_path) as pdf:

        for page_number, page in enumerate(pdf, start=1):

            text = page.get_text("text").strip()

            if text:
                pages.append({
                    "page": page_number,
                    "text": text
                })

    if not pages:
        raise ValueError(
            "No selectable text found in PDF. "
            "The document may require OCR."
        )

    return pages


def extract_docx(file_path: Path) -> list[dict]:
    """
    Extract paragraphs and tables from a DOCX document.

    DOCX page numbers are not reliable, so page is None.
    """

    document = Document(file_path)

    content = []

    # Extract paragraphs
    for paragraph in document.paragraphs:

        text = paragraph.text.strip()

        if text:
            content.append(text)

    # Extract tables
    for table in document.tables:

        for row in table.rows:

            row_text = [
                cell.text.strip()
                for cell in row.cells
                if cell.text.strip()
            ]

            if row_text:
                content.append(" | ".join(row_text))

    if not content:
        raise ValueError("No readable text found in DOCX.")

    full_text = "\n".join(content)

    return [{
        "page": None,
        "text": full_text
    }]


def extract_document(file_path: str | Path) -> list[dict]:
    """
    Validate a document and extract its text.

    Returns a list of dictionaries containing:
    page: PDF page number or None for DOCX
    text: extracted document text
    """

    path = validate_document(file_path)

    extension = path.suffix.lower()

    if extension == ".pdf":
        return extract_pdf(path)

    elif extension == ".docx":
        return extract_docx(path)

    else:
        raise ValueError(
            f"Unsupported document format: {extension}"
        )
