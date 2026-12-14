
import re

from ingestion.embedder import Embedder
from retrieval.vector_store import VectorStore


class Retriever:

    STOPWORDS = {
        "what", "was", "were", "is", "are", "the", "a", "an",
        "of", "in", "for", "to", "and", "on", "by", "with",
        "how", "much", "many", "did", "does", "do", "show",
        "tell", "me", "about", "give", "find", "please",
        "compare", "between"
    }

    METRIC_ALIASES = {
        "revenue from operations": [
            "revenue from operations",
            "total revenue from operations"
        ],

        "total revenue": [
            "total revenue",
            "total revenues"
        ],

        "profit after tax": [
            "profit after tax",
            "profit after tax for the year",
            "pat"
        ],

        "profit before tax": [
            "profit before tax",
            "pbt"
        ],

        "ebitda": [
            "ebitda",
            "ebidta",
            "profit before interest depreciation and tax"
        ],

        "other income": [
            "other income",
            "other non-operating income"
        ]
    }

    # =============================================
    # INITIALIZATION
    # =============================================

    def __init__(self, *, vector_store=None):

        self.embedder = Embedder()
        self.vector_store = VectorStore() if vector_store is None else vector_store

    # =============================================
    # TOKENIZATION
    # =============================================

    def _tokenize(self, text):

        words = re.findall(
            r"[a-zA-Z0-9]+",
            text.lower()
        )

        return {
            word for word in words
            if word not in self.STOPWORDS
        }

    # =============================================
    # FINANCIAL METRIC DETECTION
    # =============================================

    def _get_metric_aliases(self, query):

        query_lower = query.lower()

        for metric, aliases in self.METRIC_ALIASES.items():

            if metric in query_lower:
                return aliases

            if metric == "profit after tax" and re.search(
                r"\bpat\b", query_lower
            ):
                return aliases

            if metric == "profit before tax" and re.search(
                r"\bpbt\b", query_lower
            ):
                return aliases

        return []

    # =============================================
    # FINANCIAL YEAR DETECTION
    # =============================================

    def _get_year_aliases(self, query):

        match = re.search(
            r"(?:fy\s*)?20(\d{2})\s*[-–/]\s*(\d{2})",
            query,
            re.IGNORECASE
        )

        if not match:
            return []

        return [
            f"20{match.group(1)}{match.group(2)}",
            f"fy{match.group(2)}"
        ]

    # =============================================
    # REPORTING SCOPE DETECTION
    # =============================================

    def _get_requested_scopes(self, query):

        query_lower = query.lower()

        standalone_requested = bool(
            re.search(r"\bstandalone\b", query_lower)
        )

        group_requested = bool(
            re.search(
                r"\bgroup\b|\bconsolidated\b",
                query_lower
            )
        )

        return standalone_requested, group_requested

    def _get_chunk_scopes(self, result):

        reporting_scope = result.get("reporting_scope")

        if reporting_scope:

            scope_lower = reporting_scope.lower()

            return (
                "standalone" in scope_lower,
                "group" in scope_lower
            )

        content_lower = (
            result.get("text") or ""
        ).lower()

        standalone_found = bool(
            re.search(
                r"financial performance\s*:\s*ongc\s*\(standalone\)",
                content_lower
            )
        )

        group_found = bool(
            re.search(
                r"financial performance\s*:\s*ongc\s*\(group\)",
                content_lower
            )
            or re.search(
                r"robust performance of ongc group|"
                r"consolidated performance of ongc group|"
                r"performance highlights of ongc group|"
                r"economic performance highlights of ongc group",
                content_lower
            )
        )

        if "reporting scope: ongc standalone" in content_lower:
            standalone_found = True

        if "reporting scope: ongc group" in content_lower:
            group_found = True

        return standalone_found, group_found

    def _get_scope_score(self, query, result):

        standalone_requested, group_requested = (
            self._get_requested_scopes(query)
        )

        standalone_found, group_found = (
            self._get_chunk_scopes(result)
        )

        if not standalone_requested and not group_requested:
            return 0.0

        if standalone_requested and group_requested:

            if standalone_found and group_found:
                return 1.0

            if standalone_found or group_found:
                return 0.5

            return 0.0

        if standalone_requested:
            return 1.0 if standalone_found else 0.0

        if group_requested:
            return 1.0 if group_found else 0.0

        return 0.0

    # =============================================
    # REQUESTED REPORT YEAR
    # =============================================

    def _get_requested_report_year(self, query):
        match = re.search(
            r"(?:fy\s*)?(20\d{2})\s*[-–/]\s*(\d{2})",
            query,
            re.IGNORECASE
        )
        if not match:
            return None
        return f"{match.group(1)}-{match.group(2)}"

    def _get_report_year(self, result):
        filename = (result.get("filename") or "").lower()
        match = re.search(r"ar(\d{2})[-_](\d{2})", filename)
        if not match:
            return None
        return f"20{match.group(1)}-{match.group(2)}"

    def _get_report_year_score(self, requested_year, result):
        if not requested_year:
            return 0.0
        return 1.0 if self._get_report_year(result) == requested_year else 0.0

    # =============================================
    # QUERY EXPANSION
    # =============================================

    def _expand_query(self, query):

        aliases = self._get_metric_aliases(query)

        if not aliases:
            return []

        year_match = re.search(
            r"20\d{2}\s*[-–/]\s*\d{2}",
            query,
            re.IGNORECASE
        )

        year = year_match.group(0) if year_match else ""
        metric = aliases[0]

        expanded_queries = [
            f"ONGC financial performance {metric} {year}",
            f"ONGC annual report financial statements {metric} {year}"
        ]

        standalone_requested, group_requested = (
            self._get_requested_scopes(query)
        )

        if standalone_requested:

            expanded_queries.append(
                f"ONGC Standalone financial performance "
                f"{metric} {year}"
            )

        if group_requested:

            expanded_queries.append(
                f"ONGC Group consolidated financial performance "
                f"{metric} {year}"
            )

        return expanded_queries

    # =============================================
    # RESULT DEDUPLICATION
    # =============================================

    def _get_result_key(self, result):

        return (
            result.get("document_id"),
            result.get("chunk_id"),
            result.get("content_type", "text"),
            result.get("table_id")
        )

    def _merge_ranked_results(self, *result_lists):

        merged = {}

        for results in result_lists:

            for result in results:

                key = self._get_result_key(result)

                if (
                    key not in merged
                    or result.get("score", 0.0)
                    > merged[key].get("score", 0.0)
                ):

                    merged[key] = dict(result)

        ranked = list(merged.values())

        ranked.sort(
            key=lambda item: item.get("score", 0.0),
            reverse=True
        )

        return ranked

    # =============================================
    # RECIPROCAL RANK FUSION (RRF)
    # =============================================

    def _fuse_results(
        self,
        result_lists,
        rrf_k=60
    ):

        combined = {}
        rrf_scores = {}

        active_lists = [
            (source, results)
            for source, results in result_lists
            if results
        ]

        # Process dense and BM25 rankings
        for source, results in active_lists:

            for rank, result in enumerate(
                results,
                start=1
            ):

                key = self._get_result_key(result)

                if key not in combined:

                    combined[key] = dict(result)

                    combined[key]["dense_score"] = None
                    combined[key]["bm25_score"] = None

                    rrf_scores[key] = 0.0

                # RRF contribution
                rrf_scores[key] += (
                    1.0 / (rrf_k + rank)
                )

                # Preserve original dense score
                if source == "dense":

                    current_score = result.get(
                        "score", 0.0
                    )

                    previous_score = combined[key].get(
                        "dense_score"
                    )

                    if (
                        previous_score is None
                        or current_score > previous_score
                    ):

                        combined[key]["dense_score"] = current_score

                # Preserve original BM25 score
                elif source == "bm25":

                    current_score = result.get(
                        "score", 0.0
                    )

                    previous_score = combined[key].get(
                        "bm25_score"
                    )

                    if (
                        previous_score is None
                        or current_score > previous_score
                    ):

                        combined[key]["bm25_score"] = current_score

        # Maximum possible RRF score for normalization
        max_possible_score = (
            len(active_lists) / (rrf_k + 1)
            if active_lists else 1.0
        )

        fused_results = []

        for key, result in combined.items():

            raw_rrf_score = rrf_scores[key]

            hybrid_score = min(
                1.0,
                raw_rrf_score / max_possible_score
            )

            result["rrf_score"] = round(
                raw_rrf_score, 6
            )

            result["hybrid_score"] = round(
                hybrid_score, 4
            )

            # Preserve dense score for debugging
            result["score"] = (
                result["dense_score"]
                if result["dense_score"] is not None
                else 0.0
            )

            fused_results.append(result)

        fused_results.sort(
            key=lambda item: item["hybrid_score"],
            reverse=True
        )

        return fused_results

    # =============================================
    # CUSTOM RERANKING
    # =============================================

    def _rerank(self, query, results):

        query_words = self._tokenize(query)

        metric_aliases = self._get_metric_aliases(query)
        year_aliases = self._get_year_aliases(query)

        is_financial_query = bool(metric_aliases)

        for result in results:

            content = result.get("text") or ""
            content_lower = content.lower()

            content_words = self._tokenize(content)

            # Keyword relevance
            keyword_score = (
                len(query_words.intersection(content_words))
                / len(query_words)
                if query_words else 0.0
            )

            # Financial metric relevance
            metric_score = 0.0

            if metric_aliases and any(
                alias in content_lower
                for alias in metric_aliases
            ):

                metric_score = 1.0

            # Financial year relevance
            normalized_content = re.sub(
                r"[^a-z0-9]",
                "",
                content_lower
            )

            year_score = 0.0

            if year_aliases and any(
                alias in normalized_content
                for alias in year_aliases
            ):

                year_score = 1.0

            # Reporting scope relevance
            scope_score = self._get_scope_score(
                query,
                result
            )

            # Structured table relevance
            content_type = result.get(
                "content_type",
                "text"
            )

            table_score = (
                1.0
                if is_financial_query and content_type == "table"
                else 0.0
            )

            # Dense and hybrid scores
            vector_score = result.get(
                "dense_score"
            )

            if vector_score is None:
                vector_score = result.get("score", 0.0)

            hybrid_score = result.get(
                "hybrid_score",
                vector_score
            )

            # Prefer the report whose filename matches the requested FY.
            requested_report_year = self._get_requested_report_year(query)
            report_year = self._get_report_year(result)
            report_year_score = self._get_report_year_score(
                requested_report_year,
                result
            )

            # Combined relevance score (weights total 1.0).
            final_score = (
                0.25 * hybrid_score
                + 0.07 * keyword_score
                + 0.20 * metric_score
                + 0.10 * year_score
                + 0.15 * scope_score
                + 0.15 * table_score
                + 0.08 * report_year_score
            )

            result["vector_score"] = round(
                vector_score, 4
            )

            result["hybrid_score"] = round(
                hybrid_score, 4
            )

            result["keyword_score"] = round(
                keyword_score, 4
            )

            result["metric_score"] = metric_score
            result["year_score"] = year_score
            result["scope_score"] = scope_score
            result["table_score"] = table_score
            result["requested_report_year"] = requested_report_year
            result["report_year"] = report_year
            result["report_year_score"] = report_year_score

            result["rerank_score"] = round(
                final_score, 4
            )

        results.sort(
            key=lambda item: item["rerank_score"],
            reverse=True
        )

        return results

    # =============================================
    # ADJACENT CONTEXT EXPANSION
    # =============================================

    def _expand_with_adjacent_context(self, ranked_results,
                                      neighbors_each_side=1):
        """Append nearby text chunks while retaining original ranked hits."""
        if not ranked_results:
            return ranked_results

        neighbours_by_seed = self.vector_store.get_adjacent_text_chunks(
            ranked_results,
            neighbors_each_side=neighbors_each_side
        )

        expanded = []
        seen = set()

        # Keep the semantically ranked hits first.
        for result in ranked_results:
            key = self._get_result_key(result)
            if key not in seen:
                item = dict(result)
                item["is_adjacent_context"] = False
                item["anchor_chunk_id"] = result.get("chunk_id")
                expanded.append(item)
                seen.add(key)

        # Append context chunks, tied to the retrieved anchor.
        for anchor in ranked_results:
            if anchor.get("content_type", "text") != "text":
                continue
            anchor_key = (
                anchor.get("document_id"),
                anchor.get("chunk_id")
            )
            for neighbour in neighbours_by_seed.get(anchor_key, []):
                key = self._get_result_key(neighbour)
                if key in seen:
                    continue
                item = dict(neighbour)
                item["is_adjacent_context"] = True
                item["anchor_chunk_id"] = anchor.get("chunk_id")
                item["rerank_score"] = anchor.get("rerank_score", 0.0)
                item["hybrid_score"] = 0.0
                item["retrieval_role"] = "adjacent_context"
                expanded.append(item)
                seen.add(key)

        print(
            f"[ADJACENT DEBUG] Original: {len(ranked_results)} | "
            f"Expanded: {len(expanded)} | "
            f"Added: {len(expanded) - len(ranked_results)}"
        )

        return expanded

    # =============================================
    # MAIN HYBRID RETRIEVAL
    # =============================================

    def retrieve(
        self,
        query,
        top_k=5,
        document_ids=None,
        mode="hybrid",
    ):

        if not query or not query.strip():
            raise ValueError(
                "Query cannot be empty."
            )

        if isinstance(top_k, bool) or not isinstance(top_k, int) or top_k < 1:
            raise ValueError(
                "top_k must be a positive integer."
            )

        if mode not in ("dense", "hybrid"):
            raise ValueError("mode must be 'hybrid' or 'dense'.")
        if document_ids is not None and not document_ids:
            return []
        if mode == "dense":
            return self.vector_store.search(
                query_vector=self.embedder.embed_query(query),
                top_k=top_k,
                document_ids=document_ids,
            )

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

        fused_results = self._fuse_results(
            result_lists
        )

        # =========================================
        # 6. CUSTOM RERANKING
        # =========================================

        ranked_results = self._rerank(
            query,
            fused_results
        )

        primary_results = ranked_results[:top_k]

        # Add one neighbouring text chunk on either side for continuity.
        # This does not alter the ranking of the original retrieved hits.
        return self._expand_with_adjacent_context(
            primary_results,
            neighbors_each_side=1
        )

    # =============================================
    # SEARCH EACH ANNUAL REPORT
    # =============================================

    def retrieve_from_each_document(
        self,
        query,
        document_id_map,
        top_k_per_document=3
    ):

        if not query or not query.strip():
            raise ValueError(
                "Query cannot be empty."
            )

        all_results = []

        for filename, document_id in document_id_map.items():

            print(
                f"\nSearching in {filename}..."
            )

            results = self.retrieve(
                query=query,
                top_k=top_k_per_document,
                document_ids=[document_id]
            )

            print(
                f"Retrieved {len(results)} results from {filename}"
            )

            all_results.extend(results)

        all_results.sort(
            key=lambda item: item["rerank_score"],
            reverse=True
        )

        return all_results
