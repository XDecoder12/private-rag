
from pathlib import Path

# Project root directory
PROJECT_ROOT = Path(__file__).resolve().parents[1]

# Where uploaded documents are stored
UPLOAD_DIR = PROJECT_ROOT / "data" / "uploads"

# Supported document formats
SUPPORTED_EXTENSIONS = {".pdf", ".docx"}

# Maximum file size: 50 MB
MAX_FILE_SIZE = 50 * 1024 * 1024


def validate_document(file_path: str | Path) -> Path:
    """
    Validate an uploaded document before processing.

    Returns:
        Path: Validated absolute document path.
    """

    path = Path(file_path).resolve()

    # 1. Check whether the file exists
    if not path.exists():
        raise FileNotFoundError(
            f"Document not found: {path}"
        )

    # 2. Check whether it is a file
    if not path.is_file():
        raise ValueError("Provided path is not a file.")

    # 3. Ensure file is inside the uploads directory
    try:
        path.relative_to(UPLOAD_DIR.resolve())
    except ValueError:
        raise ValueError(
            "Document must be inside the data/uploads directory."
        )

    # 4. Check extension
    extension = path.suffix.lower()

    if extension not in SUPPORTED_EXTENSIONS:
        raise ValueError(
            f"Unsupported file format: {extension}"
        )

    # 5. Check file size
    file_size = path.stat().st_size

    if file_size == 0:
        raise ValueError("Document is empty.")

    if file_size > MAX_FILE_SIZE:
        raise ValueError("Document exceeds the 50 MB limit.")

    # 6. Check basic file signature
    with open(path, "rb") as file:
        signature = file.read(5)

    if extension == ".pdf" and signature != b"%PDF-":
        raise ValueError("Invalid PDF file.")

    if extension == ".docx" and not signature.startswith(b"PK"):
        raise ValueError("Invalid DOCX file.")

    return path
