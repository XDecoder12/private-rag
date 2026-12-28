"""LangChain hybrid retrieval over the existing ONGC v2 collection."""

import re

from langchain_core.callbacks import CallbackManagerForRetrieverRun
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever
from pydantic import ConfigDict, Field

from retrieval.langchain.Lvector_store import LangChainVectorStore
from retrieval.retriever import Retriever


class _LangChainSearch:
    """Expose LangChain Qdrant and native BM25 to the shared ranking policy."""

    def __init__(self, store):
        self.store = store

    def search(self, query_vector, top_k, document_ids=None, content_type=None):
        return self.store.search_by_vector(
            query_vector, top_k=top_k,
            filters={"document_id": document_ids, "content_type": content_type},
        )

    def search_bm25(self, query, top_k, document_ids=None, content_type=None):
        return self.store.search_bm25(
            query, top_k=top_k,
            filters={"document_id": document_ids, "content_type": content_type},
        )

    def get_adjacent_text_chunks(self, seeds, neighbors_each_side=1):
        return self.store.get_adjacent_text_chunks(seeds, neighbors_each_side)


class _LangChainRanking(Retriever):
    def __init__(self, store):
        self.embedder = store.embedder
        self.vector_store = _LangChainSearch(store)

    def _get_report_document_ids(self, year, document_ids):
        filename = f"ar{year[2:]}.pdf"
        return self.vector_store.store.get_report_document_ids(filename, document_ids)


    METRIC_ALIASES = {
        **Retriever.METRIC_ALIASES,
        "general reserves": ["transfer to general reserves", "general reserves"],
    }

    def _rerank(self, query, results):
        ranked = super()._rerank(query, results)
        for hit in ranked:
            if hit.get("financial_table_evidence"):
                hit["rerank_score"] = round(hit["rerank_score"] + 0.30, 4)
        return sorted(ranked, key=lambda hit: hit["rerank_score"], reverse=True)

    def _get_requested_report_years(self, query):
        ranges = re.findall(r"\b(20\d{2})\s*[-–—/]\s*(?:20)?(\d{2})\b", query)
        return list(dict.fromkeys(f"{start}-{end}" for start, end in ranges))

    def _financial_table_candidates(self, query, document_ids, report_year=None):
        aliases = self._get_metric_aliases(query)
        metric = aliases[0] if aliases else ""
        standalone, group = self._get_requested_scopes(query)
        audit_fees = standalone and not group and re.search(r"\baudit fees?\b", query, re.I)
        if audit_fees:
            metric = "audit fees"
            table_query = "audit fees certification other services payment to auditors"
        elif metric == "transfer to general reserves":
            table_query = metric
        elif metric == "revenue from operations" and standalone and not group:
            table_query = "particulars revenue from operations total revenue transfer to general reserves"
        else:
            return []

        requested_year = report_year or self._get_requested_report_year(query)
        if audit_fees and requested_year and report_year is None:
            document_ids = self._get_report_document_ids(requested_year, document_ids)
            if not document_ids:
                return []
        candidates = self.vector_store.search_bm25(
            query=table_query,
            top_k=20,
            document_ids=document_ids,
            content_type="table"
        )
        metric_row = re.escape(metric).replace(r"\ ", r"\s+")
        if audit_fees:
            metric_row += r"(?:\s+certification and other services[^|\r\n]*)?"
        evidence = []
        for result in candidates:
            if requested_year and self._get_report_year(result) != requested_year:
                continue
            standalone_found, group_found = self._get_chunk_scopes(result)
            if (standalone and not group and group_found) or (
                group and not standalone and standalone_found
            ):
                continue
            if re.search(
                rf"(?im)^Row \d+:\s*(?:total\s+)?{metric_row}\s*\|\s*[^\S\r\n]*[^\r\n]*\d",
                result.get("text") or ""
            ):
                evidence.append(result)
        return evidence[:5]

    def retrieve(
        self,
        query,
        top_k=5,
        document_ids=None
    ):

        if not query or not query.strip():
            raise ValueError(
                "Query cannot be empty."
            )

        if top_k < 1:
            raise ValueError(
                "top_k must be at least 1."
            )

        years = self._get_requested_report_years(query)
        report_ids = [
            (year, ids) for year in years
            if (ids := self._get_report_document_ids(year, document_ids))
        ] if len(years) > 1 or (years and not document_ids) else []
        if report_ids:
            ranked = [
                self._retrieve_ranked(query, top_k, ids, report_year=year)
                for year, ids in report_ids
            ]
            primary_results = [
                results[index]
                for index in range(top_k)
                for results in ranked
                if index < len(results)
            ][:top_k]
        else:
            primary_results = self._retrieve_ranked(query, top_k, document_ids)[:top_k]

        return self._expand_with_adjacent_context(primary_results, neighbors_each_side=1)

    def _retrieve_ranked(self, query, top_k, document_ids, report_year=None):
        # Original query + financial expansions
        queries = [query] + self._expand_query(query)

        candidate_k = max(top_k * 20, 100)

        result_lists = []

        is_financial_query = bool(
            self._get_metric_aliases(query)
        )

        for search_query in queries:

            # =====================================
            # 1. DENSE RETRIEVAL
            # =====================================

            query_vector = self.embedder.embed_query(
                search_query
            )

            dense_results = self.vector_store.search(
                query_vector=query_vector,
                top_k=candidate_k,
                document_ids=document_ids
            )

            # =====================================
            # 2. BM25 RETRIEVAL
            # =====================================

            bm25_results = self.vector_store.search_bm25(
                query=search_query,
                top_k=candidate_k,
                document_ids=document_ids
            )

            # =====================================
            # 3. ADDITIONAL TABLE RETRIEVAL
            # =====================================

            if is_financial_query:

                dense_table_results = self.vector_store.search(
                    query_vector=query_vector,
                    top_k=candidate_k,
                    document_ids=document_ids,
                    content_type="table"
                )

                bm25_table_results = self.vector_store.search_bm25(
                    query=search_query,
                    top_k=candidate_k,
                    document_ids=document_ids,
                    content_type="table"
                )

                # Merge table results into their
                # respective retrieval channels.
                dense_results = self._merge_ranked_results(
                    dense_results,
                    dense_table_results
                )

                bm25_results = self._merge_ranked_results(
                    bm25_results,
                    bm25_table_results
                )

            # =====================================
            # 4. ADD RANKINGS FOR RRF
            # =====================================

            result_lists.append(
                ("dense", dense_results)
            )

            result_lists.append(
                ("bm25", bm25_results)
            )

        # =========================================
        # 5. RECIPROCAL RANK FUSION
        # =========================================

        financial_tables = self._financial_table_candidates(query, document_ids, report_year)
        evidence_keys = {self._get_result_key(result) for result in financial_tables}
        if financial_tables:
            result_lists.append(("bm25", financial_tables))
        if re.search(r"\bcrude oil\b", query, re.I) and re.search(r"\breali[sz]\w*", query, re.I):
            pricing = self.vector_store.search_bm25(
                "crude oil price realization realised bbl usd",
                top_k=20,
                document_ids=document_ids,
            )
            price_evidence = [
                result for result in pricing
                if re.search(
                    r"\breali[sz]\w*[^.!?]{0,45}(?:USD|US\$)\s*\d+(?:\.\d+)?\s*/\s*bbl",
                    result.get("text") or "",
                    re.I,
                )
            ]
            if price_evidence:
                result_lists.append(("bm25", price_evidence))
                evidence_keys.update(self._get_result_key(result) for result in price_evidence)
        fused_results = self._fuse_results(
            result_lists
        )
        for result in fused_results:
            if self._get_result_key(result) in evidence_keys:
                result["financial_table_evidence"] = True

        # =========================================
        # 6. CUSTOM RERANKING
        # =========================================

        return self._rerank(
            query,
            fused_results
        )


class LangChainHybridRetriever(BaseRetriever):
    """Fetch ranked anchors and adjacent context as LangChain Documents."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    store: LangChainVectorStore = Field(
        default_factory=lambda: LangChainVectorStore(read_only=True),
        exclude=True,
    )
    top_k: int = Field(default=5, ge=1)
    document_ids: list[str] | None = None

    def model_post_init(self, __context):
        self.store.require_bm25_index()

    def _get_relevant_documents(
        self, query: str, *, run_manager: CallbackManagerForRetrieverRun
    ) -> list[Document]:
        hits = _LangChainRanking(self.store).retrieve(
            query, top_k=self.top_k, document_ids=self.document_ids or None,
        )
        documents = []
        for hit in hits:
            metadata = dict(hit)
            text = metadata.pop("text")
            point_id = metadata.get("_id")
            documents.append(Document(
                id=str(point_id) if point_id is not None else None,
                page_content=text,
                metadata=metadata,
            ))
        return documents
