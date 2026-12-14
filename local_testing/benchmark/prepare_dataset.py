import argparse
import hashlib
import io
import json
import re
import sys
from collections import Counter
from contextlib import redirect_stdout
from pathlib import Path

import pymupdf

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

from ingestion.chunker import chunk_pages
from ingestion.extractor import extract_document
from ingestion.loader import UPLOAD_DIR, validate_document

DOCUMENTS = {"MMManual070922.pdf": 433, "ONGC Discipline and appeal rules.pdf": 103}
GROUND_TRUTH = HERE / "ground_truth.json"
MANIFEST = HERE / "ground_truth_manifest.json"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def fingerprint(data):
    return digest(json.dumps(data, sort_keys=True).encode())


def save_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, indent=2, allow_nan=False), encoding="utf-8")
    temporary.replace(path)


def inspect_documents():
    missing = []
    documents = {}
    for filename, expected in DOCUMENTS.items():
        path = UPLOAD_DIR / filename
        if not path.is_file():
            missing.append(str(path))
            print(f"Missing PDF: {path}", flush=True)
            continue
        with pymupdf.open(validate_document(path)) as pdf:
            count = len(pdf)
        print(f"{filename}: {count} physical pages (expected {expected})", flush=True)
        documents[filename] = {"pages": count, "sha256": digest(path.read_bytes())}
    if missing:
        raise ValueError("Missing required PDF files: " + "; ".join(missing))
    return documents


def read_labels(documents):
    if not GROUND_TRUTH.is_file():
        raise ValueError(f"Locally verified labels are required at {GROUND_TRUTH}")
    raw = GROUND_TRUTH.read_bytes()
    questions = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(questions, list):
        raise ValueError("Ground truth must be a JSON array")
    counts = Counter()
    ids = set()
    prompts = set()
    for index, row in enumerate(questions, 1):
        if not isinstance(row, dict):
            raise ValueError(f"Invalid ground-truth row {index}")
        fields = ("test_id", "question", "document", "expected_answer",
                  "section_reference", "category", "difficulty")
        if any(not isinstance(row.get(key), str) or not row[key].strip() for key in fields):
            raise ValueError(f"Missing required string in ground-truth row {index}")
        document = row["document"]
        pages = row.get("relevant_pages")
        if (document not in documents or not isinstance(pages, list) or not pages
                or any(type(page) is not int or not 1 <= page <= documents[document]["pages"]
                       for page in pages) or len(set(pages)) != len(pages)):
            raise ValueError(f"Invalid or duplicate physical pages in row {index}")
        prompt = " ".join(row["question"].casefold().split())
        if row["test_id"] in ids or prompt in prompts:
            raise ValueError(f"Duplicate ID or question in row {index}")
        ids.add(row["test_id"])
        prompts.add(prompt)
        counts[document] += 1
    if any(counts[name] < 30 for name in documents):
        raise ValueError("At least 30 verified questions are required per document")
    return questions, {"ground_truth_sha256": digest(raw), "documents": documents}


def canonical_chunks(documents, config, cache):
    sources = [ROOT / "ingestion" / filename
               for filename in ("loader.py", "extractor.py", "chunker.py")]
    settings = {"documents": documents, "pymupdf": pymupdf.VersionBind,
                "source_hashes": {path.name: digest(path.read_bytes()) for path in sources},
                "chunk_size": config["chunk_size"], "overlap": config["overlap"]}
    path = cache / f"corpus-{fingerprint(settings)}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    chunks = []
    extraction = {}
    for filename, info in documents.items():
        print(f"Extracting {filename}", flush=True)
        # The production extractor can include exception details in its output.
        # Keep only physical page numbers from its table warnings.
        extraction_log = io.StringIO()
        with redirect_stdout(extraction_log):
            pages = extract_document(UPLOAD_DIR / filename)
        table_warnings = sorted({int(page) for page in re.findall(
            r"Table extraction warning on page (\d+):", extraction_log.getvalue())})
        page_numbers = {page["page"] for page in pages}
        if len(page_numbers) != len(pages) or not page_numbers <= set(range(1, info["pages"] + 1)):
            raise ValueError(f"Unexpected page metadata for {filename}")
        document_id = digest(f"{filename}:{info['sha256']}".encode())
        document_chunks = chunk_pages(pages, config["chunk_size"], config["overlap"])
        if not document_chunks:
            raise ValueError(f"No chunks generated for {filename}")
        chunks.extend(dict(chunk, filename=filename, document_id=document_id)
                      for chunk in document_chunks)
        table_count = sum(chunk["content_type"] == "table" for chunk in document_chunks)
        extraction[filename] = {
            "physical_pages": info["pages"], "extracted_pages": len(pages),
            "empty_pages": sorted(set(range(1, info["pages"] + 1)) - page_numbers),
            "table_warning_pages": table_warnings,
            "text_chunks": len(document_chunks) - table_count, "table_chunks": table_count,
            "total_chunks": len(document_chunks),
            "average_chunk_characters": sum(len(c["text"]) for c in document_chunks) / len(document_chunks),
        }
        print(f"{filename}: {len(pages)}/{info['pages']} extracted pages, "
              f"{len(document_chunks)} chunks, {len(table_warnings)} table-warning pages", flush=True)
    result = {"settings": settings, "extraction": extraction, "chunks": chunks}
    save_json(path, result)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze-reviewed", action="store_true",
                        help="Attest that you manually checked every answer and physical page")
    args = parser.parse_args()
    documents = inspect_documents()
    if args.freeze_reviewed:
        questions, manifest = read_labels(documents)
        if MANIFEST.exists() and json.loads(MANIFEST.read_text()) != manifest:
            raise ValueError("Existing freeze differs. Archive it locally before a new evaluation.")
        save_json(MANIFEST, manifest)
        print(f"Froze {len(questions)} reviewed questions")


if __name__ == "__main__":
    try:
        main()
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
