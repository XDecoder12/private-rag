"""V2 answer pipeline using report-scoped LangChain retrieval."""

import re
from functools import lru_cache
from itertools import zip_longest
from pathlib import Path

import pymupdf

from generation.updated_rag_pipeline_v6 import (
    RAGPipeline,
    chunk_scope,
    extract_financial_years,
    requested_scope,
)
from ingestion.langchain.Lingestor import LangChainDocumentIngestor
from ingestion.loader import UPLOAD_DIR
from retrieval.langchain.Lvector_store import LangChainVectorStore


_YEAR = r"\b(?:FY\s*)?(20\d{2})\s*[-–—/]\s*(?:20)?(\d{2})\b"
_SOURCE_YEAR = re.compile(_YEAR + r"\s+(?:(?:integrated|annual)\s+)*report\b", re.I)
_QUERY_FILLER = re.compile(
    r"\b(?:what|which|when|how|who|was|were|did|does|is|are|the|of|in|by|for|to|as|"
    r"and|its|it|according|annual|report|ongc|give|stated|including)\b", re.I,
)


@lru_cache(maxsize=32)
def _financial_sections(path, document_id, size, modified):
    """Read financial-section bookmarks only from the indexed PDF version."""
    try:
        if LangChainDocumentIngestor.generate_document_id(path) != document_id:
            return ()
        with pymupdf.open(path) as document:
            outline = document.get_toc()
            end_of_document = len(document) + 1
    except (OSError, RuntimeError, ValueError):
        return ()

    sections = []
    for index, (level, title, page) in enumerate(outline):
        title = title.lower()
        if re.search(r"\(standalone\)|\bstandalone financial statements\b", title):
            scope = "standalone"
        elif re.search(r"\bconsolidated financial statements\b|\bpart[-\s]*\d+\s+consolidated\b", title):
            scope = "group"
        else:
            continue
        end = next(
            (next_page for next_level, _, next_page in outline[index + 1:]
             if next_level <= level and next_page > page),
            end_of_document,
        )
        if 0 < page < end:
            sections.append((page, end, scope))
    return tuple(sections)


def _with_section_scope(hit):
    if chunk_scope(hit) != "unknown":
        return hit
    filename, doc_id, page = (hit.get(key) for key in ("filename", "document_id", "page"))
    if not filename or Path(filename).name != filename or not doc_id or not isinstance(page, int):
        return hit
    path = UPLOAD_DIR / filename
    if path.suffix.lower() != ".pdf":
        return hit
    try:
        stat = path.stat()
    except OSError:
        return hit
    scopes = {
        scope for start, end, scope in _financial_sections(path, doc_id, stat.st_size, stat.st_mtime_ns)
        if start <= page < end
    }
    if len(scopes) == 1:
        return {**hit, "reporting_scope": scopes.pop()}
    return hit


class LangChainAnswerRetriever:
    """Keep dense and lexical evidence from each requested annual report."""

    def __init__(self, store=None):
        self.store = store if store is not None else LangChainVectorStore(read_only=True)
        self.store.require_bm25_index()

    def _candidates(self, query, keywords, filters, limit):
        dense = self.store.search(query, top_k=limit, filters=filters)
        lexical = self.store.search_bm25(keywords, top_k=limit, filters=filters)
        unique = {}
        for pair in zip_longest(dense, lexical):
            for hit in pair:
                if hit is None:
                    continue
                key = (hit.get("document_id"), hit.get("chunk_id"), hit.get("table_id"))
                unique.setdefault(key, hit)
        return list(unique.values())[:limit]

    def retrieve(self, query, top_k=8, document_ids=None):
        named_years = [f"{year}-{end}" for year, end in _SOURCE_YEAR.findall(query)]
        years = list(dict.fromkeys(named_years or extract_financial_years(query)))
        documents = [
            {"filename": f"ar{year[2:]}.pdf", "document_id": document_ids}
            for year in years
        ] or [{"document_id": document_ids}]
        keywords = " ".join(_QUERY_FILLER.sub(" ", re.sub(_YEAR, " ", query)).split()) or query
        candidates = [
            self._candidates(query, keywords, filters, top_k)
            for filters in documents
        ]
        hits = [hit for group in zip_longest(*candidates) for hit in group if hit is not None][:top_k]
        if requested_scope(query) != "any":
            hits = [_with_section_scope(hit) for hit in hits]
        return hits

    def retrieve_from_each_document(self, query, document_id_map, top_k_per_document=8):
        return [
            hit for doc_id in document_id_map.values()
            for hit in self.retrieve(query, top_k=top_k_per_document, document_ids=[doc_id])
        ]


class LangChainRAGPipeline(RAGPipeline):
    def __init__(self, store=None):
        super().__init__(retriever=LangChainAnswerRetriever(store), diagnostics=False)

    def ask(self, question, top_k=8):
        return super().ask(question, top_k=top_k)
