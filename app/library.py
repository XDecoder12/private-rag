"""Reconcile local originals with their indexes without counting vector replicas."""
import hashlib
from functools import lru_cache
from pathlib import Path

from ingestion.loader import SUPPORTED_EXTENSIONS

MANUAL_INDEXES = ("ongc_manual_hr_index", "ongc_manual_mm_index")


@lru_cache(maxsize=512)
def describe(path, size, modified, changed):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    pages = None
    if path.suffix.lower() == ".pdf":
        import pymupdf
        try:
            with pymupdf.open(path) as pdf:
                pages = pdf.page_count
        except (RuntimeError, ValueError, OSError):
            pass
    return digest.hexdigest(), pages


def index_rows(client, collection):
    rows = {}
    offset = None
    while True:
        points, offset = client.scroll(
            collection_name=collection, limit=1500, offset=offset,
            with_payload=["document_id", "filename"], with_vectors=False,
        )
        for point in points:
            payload = point.payload or {}
            key = payload.get("document_id")
            if key:
                row = rows.setdefault(key, {"document_id": key, "filename": payload.get("filename"),
                                            "chunk_count": 0, "collection": collection})
                row["chunk_count"] += 1
        if offset is None:
            return rows


def inventory(folder, records, client, primary):
    by_path = {r["stored_name"]: r for r in records}
    files = sorted((p for p in folder.iterdir() if p.is_file() and not p.is_symlink()
                    and p.suffix.lower() in SUPPORTED_EXTENSIONS and not p.name.startswith("~$")),
                   key=lambda p: p.name.casefold()) if folder.is_dir() else []
    rows = index_rows(client, primary)
    managed = {r["document_id"] for r in records}
    by_name = {r["filename"]: r for key,r in rows.items() if key not in managed}
    if any(p.name not in by_path and p.name not in by_name for p in files):
        for collection in MANUAL_INDEXES:
            if client.collection_exists(collection):
                for row in index_rows(client, collection).values():
                    by_name.setdefault(row["filename"], row)
    docs = []
    for path in files:
        record = by_path.get(path.name)
        try:
            stat = path.stat()
            digest, pages = describe(path, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
        except FileNotFoundError:
            continue
        row = rows.get(record["document_id"]) if record else by_name.get(path.name)
        stable_id = hashlib.sha256(f"{path.name}:{digest}".encode()).hexdigest()
        doc_id = record["document_id"] if record else (row or {}).get("document_id", stable_id)
        status = (record or {}).get("status", "Indexed")
        if not row and status in ("Indexed", "ready"):
            status = "Not indexed"
        docs.append(dict(document_id=doc_id, filename=record["filename"] if record else path.name,
                         chunk_count=row["chunk_count"] if row else 0,
                         collection=row["collection"] if row else None,
                         pages=(record or {}).get("pages") or pages, status=status,
                         managed=bool(record), _digest=digest))
    return docs


def selectable(doc):
    """Use the same access and indexing rules for the picker and chat."""
    return bool(doc.get("allowed")) and doc.get("status") in (None, "ready", "Indexed")


def distinct(docs):
    # Decide which copy to display after checking this viewer's permissions.
    chosen = {}
    for row in sorted(docs, key=lambda d: (not d.get("allowed"), not d.get("chunk_count"),
                                           not d.get("managed"), d["filename"].casefold())):
        item = row.copy()
        chosen.setdefault(item.pop("_digest", item["document_id"]), item)
    return sorted(chosen.values(), key=lambda d: (d.get("corpus",""), d["filename"].casefold()))
