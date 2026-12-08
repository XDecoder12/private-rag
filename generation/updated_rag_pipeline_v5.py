import re

from retrieval.retriever import Retriever
from generation.llm import LLMService
from generation.prompts import SYSTEM_PROMPT
from generation.analytics import calculate_yoy

# Version 5: generic revenue defaults to Revenue from Operations.


# ==================================================
# DOCUMENT REGISTRY
# ==================================================

DOCUMENT_ID_MAP = {
    "ar21-22.pdf": "9b83748d5fd7533bfc685c8f5e3f44443ef589909983c27b27b20609b536684d",
    "ar22-23.pdf": "70d80d655476cde7567d8bb97d2e09a70308a671fe6f102a1dc0ba135c7ab5df",
    "ar23-24.pdf": "7fce54be522fede6b96f7f07fc7cd63f43aad9f6904fa75f8baa8b0ed3b49d68",
    "ar24-25.pdf": "c579ecdc966be0c18ebdc74cda2e7c17c6374937cffa1d4e42e2c9a9954fb0ad",
    "ar25-26.pdf": "357db04a16c43dc18589925fce58d06caa07035428f21a8cef5212ec7e531abb"
}


# ==================================================
# FINANCIAL YEAR PARSING AND ROUTING
# ==================================================

def extract_financial_years(question: str) -> list:
    """
    Extract explicit Indian financial years such as FY 2022-23.
    Returns normalised values like ["2022-23", "2023-24"].
    """
    pattern = re.compile(
        r"\b(?:FY|F\.?Y\.?)\s*['’]?\s*"
        r"(20\d{2})\s*[-–/]\s*(\d{2}|20\d{2})\b",
        re.IGNORECASE
    )

    years = []
    for start, end in pattern.findall(question):
        end_year = end[-2:]
        value = f"{start}-{end_year}"
        if value not in years:
            years.append(value)

    return years


def year_aliases(financial_year: str) -> set:
    """Return common ways an annual report may label one financial year."""
    start, end = financial_year.split("-")
    short_end = end[-2:]

    return {
        f"{start}{end}",
        f"{start}{short_end}",
        f"fy{start}{end}",
        f"fy{start}{short_end}",
        f"fy{short_end}",
        f"fy'{short_end}",
        f"fy’{short_end}",
        f"fy{short_end}",
    }


def chunk_mentions_year(chunk: dict, financial_year: str) -> bool:
    text = (chunk.get("text") or "").lower()
    compact = re.sub(r"[^a-z0-9]", "", text)

    # Full year notation, e.g. 2023-24.
    start, end = financial_year.split("-")
    if f"{start}{end}" in compact or f"{start}{end[-2:]}" in compact:
        return True

    # Annual report table notation, e.g. FY'24 / FY’24.
    aliases = year_aliases(financial_year)
    return any(alias in compact for alias in aliases)


def is_financial_question(question: str) -> bool:
    q = question.lower()
    terms = (
        "revenue", "income", "ebitda", "ebidta", "pat",
        "profit", "loss", "pbt", "eps", "dividend",
        "assets", "liabilities", "debt", "net worth",
        "cash flow", "capital employed"
    )
    return any(term in q for term in terms)


def is_yoy_question(question: str) -> bool:
    """Detect requests for year-on-year or percentage-growth calculations."""
    q = re.sub(r"\s+", " ", question.lower())
    phrases = (
        "year-on-year", "year on year", "yoy",
        "percentage change", "percent change",
        "growth rate", "annual growth",
    )
    return any(phrase in q for phrase in phrases)


def is_comparison_question(question: str) -> bool:
    q = question.lower()
    years = extract_financial_years(question)

    # Two or more explicitly named FYs always mean a comparison/range.
    if len(years) >= 2:
        return True

    comparison_phrases = (
        "compare", "comparison", "across years", "across all years",
        "across all five", "each year", "every year", "year by year",
        "over the years", "historical trend", "historical comparison",
        "year-on-year", "year on year", "from year to year",
        "across financial years", "trend"
    )
    return any(phrase in q for phrase in comparison_phrases)


# ==================================================
# REPORTING SCOPE
# ==================================================

def requested_scope(question: str) -> str:
    q = question.lower()

    asks_standalone = (
        "standalone" in q or "stand-alone" in q
    )
    asks_group = (
        "ongc group" in q
        or "consolidated" in q
        or "group pat" in q
        or "group revenue" in q
        or "group ebitda" in q
    )

    if asks_standalone and asks_group:
        return "both"
    if asks_standalone:
        return "standalone"
    if asks_group:
        return "group"
    return "any"


def normalise_scope(value) -> str:
    if not value:
        return "unknown"

    value = str(value).lower()
    if "standalone" in value or "stand-alone" in value:
        return "standalone"
    if "group" in value or "consolidated" in value:
        return "group"
    return "unknown"


def chunk_scope(chunk: dict) -> str:
    metadata_scope = normalise_scope(chunk.get("reporting_scope"))
    if metadata_scope != "unknown":
        return metadata_scope

    raw_text = chunk.get("text") or ""

    # Annual-report page headers often list BOTH navigation labels:
    # "Standalone Financial Statements" and "Consolidated Financial Statements".
    # These are not evidence that a passage belongs to both scopes.
    useful_lines = []
    for line in raw_text.splitlines():
        normalised_line = re.sub(r"\s+", " ", line.lower()).strip(" :|")
        if normalised_line in (
            "standalone financial statements",
            "stand-alone financial statements",
            "consolidated financial statements",
        ):
            continue
        useful_lines.append(line)

    text = "\\n".join(useful_lines).lower()

    # Strong, explicit financial-performance headings take priority.
    if re.search(
        r"financial performance\\s*:\\s*ongc\\s*\\(\\s*stand.?alone\\s*\\)",
        text
    ):
        return "standalone"
    if re.search(
        r"financial performance\\s*:\\s*ongc\\s*\\(\\s*group\\s*\\)",
        text
    ):
        return "group"

    # Explicit section/table headings used in ONGC annual reports.
    standalone_markers = (
        "standalone financial highlights",
        "highlights of standalone financial statements",
        "standalone performance at a glance",
        "financial performance of ongc (standalone)",
    )
    group_markers = (
        "ongc group",
        "group performance at a glance",
        "performance highlights of ongc group",
        "financial performance of ongc (group)",
        "consolidated performance of ongc group",
    )

    has_standalone = any(marker in text for marker in standalone_markers)
    has_group = any(marker in text for marker in group_markers)

    if has_standalone and not has_group:
        return "standalone"
    if has_group and not has_standalone:
        return "group"

    return "unknown"


def filter_by_scope(chunks: list, scope: str) -> list:
    if scope == "any":
        return chunks

    if scope == "both":
        matching = [
            chunk for chunk in chunks
            if chunk_scope(chunk) in ("standalone", "group")
        ]
        return matching

    matching = [
        chunk for chunk in chunks
        if chunk_scope(chunk) == scope
    ]

    # Do not silently return evidence from the opposite scope.
    return matching


# ==================================================
# METRIC RELEVANCE
# ==================================================

def metric_aliases(question: str) -> list:
    """
    Resolve the requested financial metric.

    Generic "revenue" defaults to "Revenue from Operations", unless the
    question explicitly asks for "Total Revenue" or "Total Income".
    """
    q = re.sub(r"\s+", " ", question.lower()).strip()

    # Explicitly named revenue measures take precedence.
    if any(term in q for term in (
        "revenue from operations",
        "total revenue from operations",
        "revenue operations",
    )):
        return [
            "revenue from operations",
            "total revenue from operations",
            "revenue operations",
        ]

    if "total revenue" in q:
        return ["total revenue"]

    if "total income" in q:
        return ["total income"]

    if "ebitda" in q or "ebidta" in q:
        return ["ebitda", "ebidta"]

    if any(term in q for term in ("profit after tax", "net profit", "pat")):
        return ["pat", "profit after tax", "net profit"]

    if "profit before tax" in q or re.search(r"\bpbt\b", q):
        return ["pbt", "profit before tax"]

    if re.search(r"\beps\b", q):
        return ["eps"]

    if "dividend" in q:
        return ["dividend"]

    if "assets" in q:
        return ["assets"]

    if "liabilities" in q:
        return ["liabilities"]

    if "debt" in q or "borrowings" in q:
        return ["debt", "borrowings"]

    if "net worth" in q:
        return ["net worth"]

    if "cash flow" in q:
        return ["cash flow"]

    if "capital employed" in q:
        return ["capital employed"]

    # Deliberate default: unqualified "revenue" means Revenue from Operations.
    if re.search(r"\brevenue\b", q):
        return [
            "revenue from operations",
            "total revenue from operations",
            "revenue operations",
        ]

    return []


def chunk_mentions_metric(chunk: dict, aliases: list) -> bool:
    if not aliases:
        return True
    text = (chunk.get("text") or "").lower()
    return any(alias in text for alias in aliases)


def select_year_and_metric_evidence(
    chunks: list,
    years: list,
    aliases: list
) -> list:
    """
    Keep evidence that actually contains the requested metric and FY.
    A table may contain two adjacent FY columns; retain it intact so
    the model can read the header and select the correct column.
    """
    selected = []

    for chunk in chunks:
        if not chunk_mentions_metric(chunk, aliases):
            continue

        if years and not any(
            chunk_mentions_year(chunk, year) for year in years
        ):
            continue

        selected.append(chunk)

    return selected



def infer_corpus_financial_years(question: str, years: list) -> list:
    """
    Infer the five indexed report years only when the user explicitly asks
    for all five financial years / the last five financial years.
    """
    if years:
        return years

    q = re.sub(r"\s+", " ", question.lower())
    phrases = (
        "all five financial years",
        "all 5 financial years",
        "last five financial years",
        "last 5 financial years",
        "past five financial years",
        "past 5 financial years",
    )
    if not any(phrase in q for phrase in phrases):
        return years

    inferred = []
    for filename in DOCUMENT_ID_MAP:
        match = re.fullmatch(r"ar(\d{2})-(\d{2})\.pdf", filename.lower())
        if match:
            start, end = match.groups()
            inferred.append(f"20{start}-{end}")

    return sorted(inferred, key=lambda year: int(year.split("-")[0]))


def expand_financial_year_range(years: list) -> list:
    """Expand an explicitly stated FY range into inclusive financial years."""
    if len(years) != 2:
        return years
    start = int(years[0].split("-")[0])
    end = int(years[1].split("-")[0])
    if end < start or end - start > 20:
        return years
    return [f"{year}-{str(year + 1)[-2:]}" for year in range(start, end + 1)]


def _header_year(cell: str):
    """Convert a table header such as FY’25 or 2024-25 into FY start year."""
    value = cell.lower().replace("’", "'").strip()
    full = re.search(r"(20\d{2})\s*[-–/]\s*(\d{2}|20\d{2})", value)
    if full:
        return int(full.group(1))
    short = re.search(r"(?:fy\s*['']?\s*)(\d{2})\b", value)
    if short:
        end = int(short.group(1))
        return 2000 + end - 1
    return None


def _normalise_metric_row(row: str, aliases: list) -> bool:
    lower = row.lower()
    return any(alias.lower() in lower for alias in aliases)


def _numeric_tokens(text: str) -> list:
    """Extract standalone financial numbers while preserving parentheses."""
    return re.findall(r"(?<![A-Za-z])\(?-?\d[\d,]*(?:\.\d+)?\)?", text)


def _parse_metric_values_from_text(chunk: dict, years: list, aliases: list,
                                   scope: str) -> dict:
    """
    Parse a requested metric from either structured rows or linearized PDF text.

    For linearized text, use only the nearest table-header year labels before
    the metric row, then read the first matching numeric cells after that row.
    This avoids accidentally collecting FY labels from unrelated prose earlier
    in the same chunk.
    """
    text = chunk.get("text") or ""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return {}

    chunk_reporting_scope = chunk_scope(chunk)
    if scope in ("group", "standalone") and chunk_reporting_scope != scope:
        return {}

    # Structured table chunks: Row 1 contains headers, following rows contain cells.
    row1_index = next(
        (i for i, line in enumerate(lines)
         if re.match(r"Row\s+1\s*:\s*", line, re.I)),
        None
    )
    if row1_index is not None:
        header_match = re.match(r"Row\s+1\s*:\s*(.*)", lines[row1_index], re.I)
        header_cells = [cell.strip() for cell in header_match.group(1).split("|")]
        header_years = [_header_year(cell) for cell in header_cells]
        for line in lines[row1_index + 1:]:
            row_match = re.match(r"Row\s+\d+\s*:\s*(.*)", line, re.I)
            if not row_match:
                continue
            cells = [cell.strip() for cell in row_match.group(1).split("|")]
            if not cells or not _normalise_metric_row(cells[0], aliases):
                continue
            values = {}
            for index, start_year in enumerate(header_years):
                if start_year is None or index >= len(cells):
                    continue
                fy = f"{start_year}-{str(start_year + 1)[-2:]}"
                raw = cells[index].replace(",", "").strip()
                if fy in years and re.fullmatch(r"\(?-?\d+(?:\.\d+)?\)?", raw):
                    values[fy] = raw
            if values:
                return _financial_records(values, chunk, chunk_reporting_scope)

    # Linearized text chunks: locate the metric label and its nearest year header.
    for metric_index, line in enumerate(lines):
        if not _normalise_metric_row(line, aliases):
            continue

        # Ignore narrative paragraphs; accept short row labels.
        if len(line) > 120:
            continue

        # Financial-performance tables can contain many metric rows between
        # the year headings and a later row such as PAT. Search farther back,
        # but use only the closest cluster of year headings so unrelated years
        # from earlier prose/tables are not mixed into this row.
        year_headers = []
        lower_bound = max(0, metric_index - 60)
        for header_index in range(lower_bound, metric_index):
            candidate = lines[header_index].strip().strip("*^()[]")
            parsed_year = _header_year(candidate)
            if parsed_year is not None:
                year_headers.append((header_index, parsed_year))

        if not year_headers:
            continue

        # Anchor on the nearest preceding FY heading, then include headings
        # within a three-line gap (e.g. FY'24, "% Increase", FY'23).
        nearest_index = year_headers[-1][0]
        header_cluster = [year_headers[-1]]
        for header in reversed(year_headers[:-1]):
            if nearest_index - header[0] <= 3:
                header_cluster.append(header)
                nearest_index = header[0]
            else:
                break

        header_years = []
        for _, parsed_year in reversed(header_cluster):
            if parsed_year not in header_years:
                header_years.append(parsed_year)

        if not header_years:
            continue

        # Read numeric cells immediately following the metric row. Stop at the
        # next textual row label, and ignore percentage/change columns beyond
        # the number of identified financial-year columns.
        values = _numeric_tokens(line)
        for following in lines[metric_index + 1:metric_index + 1 + len(header_years) + 4]:
            if len(values) >= len(header_years):
                break
            if re.match(r"^(?:[A-Za-z%]|\*|\^)", following):
                break
            values.extend(_numeric_tokens(following))

        if len(values) < len(header_years):
            continue

        parsed = {}
        for start_year, raw in zip(header_years, values):
            fy = f"{start_year}-{str(start_year + 1)[-2:]}"
            cleaned = raw.replace(",", "").strip()
            if fy in years and re.fullmatch(r"\(?-?\d+(?:\.\d+)?\)?", cleaned):
                parsed[fy] = cleaned

        if parsed:
            return _financial_records(parsed, chunk, chunk_reporting_scope)

    return {}


def _financial_records(values: dict, chunk: dict, reporting_scope: str) -> dict:
    return {
        fy: {
            "value": value,
            "unit": chunk.get("unit") or _unit_from_text(chunk.get("text", "")),
            "filename": chunk.get("filename") or "Unknown",
            "page": chunk.get("page") or "Unknown",
            "scope": reporting_scope,
        }
        for fy, value in values.items()
    }


def _unit_from_text(text: str) -> str:
    lower = (text or "").lower()

    # Annual reports use variants such as "(` Million)" and
    # "(` in million unless otherwise stated)".
    if (
        "inr million" in lower
        or "in million" in lower
        or "` million" in lower
        or "` in million" in lower
        or "₹ million" in lower
    ):
        return "INR Million"

    if "inr crore" in lower or "in crore" in lower or "` crore" in lower or "₹ crore" in lower:
        return "INR Crore"

    return "Unit not established"


def _preferred_report_for_year(financial_year: str) -> str:
    start, end = financial_year.split("-")
    return f"ar{start[-2:]}-{end}.pdf"


def extract_financial_values(chunks: list, years: list, aliases: list,
                             scope: str) -> dict:
    """Extract requested FY values, preferring each FY's own annual report."""
    found = {}
    for fy in years:
        preferred_filename = _preferred_report_for_year(fy)
        preferred_chunks = [c for c in chunks
                            if (c.get("filename") or "").lower() == preferred_filename]
        fallback_chunks = [c for c in chunks if c not in preferred_chunks]

        # Do not use a later report's comparative column if the matching
        # annual report has a direct value for this financial year.
        candidates = preferred_chunks + fallback_chunks
        for chunk in candidates:
            if not chunk_mentions_metric(chunk, aliases):
                continue
            parsed = _parse_metric_values_from_text(chunk, [fy], aliases, scope)
            if fy in parsed:
                found[fy] = parsed[fy]
                break
    return found


def format_yoy_financial_answer(
    values: dict,
    years: list,
    metric_label: str,
    scope_label: str,
) -> str:
    """Format verified values and deterministic YoY calculations."""
    missing = [year for year in years if year not in values]
    lines = [
        f"Year-on-year analysis of {metric_label} for {scope_label}:",
        "",
        "| Financial Year | Revenue | Absolute Change | YoY Change | Source |",
        "|---|---:|---:|---:|---|",
    ]

    if missing:
        for year in years:
            item = values.get(year)
            revenue = f"{item['value']} {item['unit']}" if item else "Not verified"
            source = (
                f"{item['filename']}, PDF p. {item['page']}"
                if item else "Evidence not retrieved"
            )
            lines.append(
                f"| FY {year} | {revenue} | — | Not calculated | {source} |"
            )
        lines.extend([
            "",
            "YoY changes were not calculated because these requested values "
            "could not be verified: "
            + ", ".join(f"FY {year}" for year in missing) + ".",
        ])
        return "\n".join(lines)

    records = [
        {
            "year": year,
            "value": values[year]["value"],
            "unit": values[year]["unit"],
            "filename": values[year]["filename"],
            "page": values[year]["page"],
        }
        for year in years
    ]
    calculated = calculate_yoy(records)

    for row in calculated:
        year = row["financial_year"]
        absolute = (
            "—" if row["absolute_change"] is None
            else f"{row['absolute_change']:+,.0f}"
        )
        percentage = (
            "—" if row["yoy_percentage"] is None
            else f"{row['yoy_percentage']:+.2f}%"
        )
        item = values[year]
        lines.append(
            f"| FY {year} | {row['revenue']:,.0f} {row['unit']} | "
            f"{absolute} | {percentage} | "
            f"{item['filename']}, PDF p. {item['page']} |"
        )

    lines.extend([
        "",
        "YoY percentage = (current-year revenue − previous-year revenue) "
        "÷ previous-year revenue × 100.",
        "Calculations use the verified values above; no figures were estimated.",
    ])
    return "\n".join(lines)


def format_deterministic_financial_answer(
    values: dict,
    years: list,
    metric_label: str,
    scope_label: str = None
):
    """Show every requested FY; preserve verified rows and mark gaps clearly."""
    missing = [year for year in years if year not in values]
    heading = f"Annual {metric_label}"
    if scope_label:
        heading += f" for {scope_label}"

    lines = [
        heading + ":",
        "",
        "| Financial Year | Value | Unit | Source |",
        "|---|---:|---|---|",
    ]

    for year in years:
        item = values.get(year)
        if item:
            lines.append(
                f"| FY {year} | {item['value']} | {item['unit']} | "
                f"{item['filename']}, PDF p. {item['page']} |"
            )
        else:
            lines.append(
                f"| FY {year} | Not verified | — | Matching evidence not retrieved |"
            )

    if missing:
        lines.extend([
            "",
            "Could not verify: " + ", ".join(f"FY {year}" for year in missing) + ".",
            "Unavailable values are not inferred from another year's comparative "
            "figures or a different reporting scope."
        ])
    else:
        lines.extend([
            "",
            "Every value was extracted from the matching metric row and "
            "financial-year column in its preferred annual report."
        ])

    return "\n".join(lines)


# ==================================================
# RAG PIPELINE
# ==================================================

class RAGPipeline:

    def __init__(self):
        self.retriever = Retriever()
        self.llm = LLMService()

    def ask(self, question: str, top_k: int = 5) -> dict:

        if not question or not question.strip():
            raise ValueError("Question cannot be empty.")
        if top_k < 1:
            raise ValueError("top_k must be at least 1.")

        question = question.strip()
        years = expand_financial_year_range(extract_financial_years(question))
        years = infer_corpus_financial_years(question, years)
        scope = requested_scope(question)
        financial = is_financial_question(question)
        comparison = is_comparison_question(question)
        aliases = metric_aliases(question)
        yoy_requested = is_yoy_question(question)

        print("\n[QUESTION]", question)
        print("[YOY CALCULATION REQUESTED]", yoy_requested)
        print("[REQUESTED SCOPE]", scope)
        print("[REQUESTED FINANCIAL YEARS]", years or "Not explicitly specified")

        # Search report-by-report for financial questions. This avoids
        # allowing one report's most semantically similar passage to
        # crowd out the report containing the requested FY.
        if financial or comparison:
            print("\n[ROUTER] Report-aware financial retrieval.")
            retrieved_chunks = self.retriever.retrieve_from_each_document(
                query=question,
                document_id_map=DOCUMENT_ID_MAP,
                top_k_per_document=max(top_k, 5)
            )
        else:
            print("\n[ROUTER] Normal semantic retrieval.")
            retrieved_chunks = self.retriever.retrieve(
                query=question,
                top_k=top_k
            )

        if not retrieved_chunks:
            return {
                "answer": "I could not find relevant information in the available documents.",
                "sources": []
            }

        original_count = len(retrieved_chunks)

        # ==================================================
        # DEBUG: INSPECT ar25-26.pdf BEFORE SCOPE FILTERING
        # ==================================================
        print("\\n" + "=" * 70)
        print("[DEBUG] ar25-26.pdf RESULTS BEFORE SCOPE FILTERING")
        print("=" * 70)

        ar25_debug_count = 0

        for chunk in retrieved_chunks:
            filename = (chunk.get("filename") or "").lower()

            if filename == "ar25-26.pdf":
                ar25_debug_count += 1

                print(f"\\n--- ar25-26 RESULT {ar25_debug_count} ---")
                print("Document:", chunk.get("filename"))
                print("Page:", chunk.get("page"))
                print("Chunk ID:", chunk.get("chunk_id"))
                print("Reporting Scope:", chunk.get("reporting_scope"))
                print("Content Type:", chunk.get("content_type"))
                print("Table ID:", chunk.get("table_id"))
                print(
                    "Reranking Score:",
                    chunk.get("rerank_score", chunk.get("score"))
                )

                print("\\nTEXT:")
                print(chunk.get("text", ""))
                print("\\n" + "-" * 70)

        if ar25_debug_count == 0:
            print("WARNING: No ar25-26.pdf chunks found in retrieved results.")

        print(
            f"\\n[DEBUG] Total ar25-26.pdf chunks before filtering: "
            f"{ar25_debug_count}"
        )

        # ==================================================
        # SCOPE FILTERING
        # ==================================================
        # Scope filtering is strict: never fall back to the opposite scope.
        if scope in ("standalone", "group", "both"):
            retrieved_chunks = filter_by_scope(retrieved_chunks, scope)

        print(
            f"\\n[SCOPE FILTER] {original_count} chunks reduced to "
            f"{len(retrieved_chunks)}."
        )

        if not retrieved_chunks:
            return {
                "answer": (
                    f"I could not establish reliable {scope} evidence "
                    "for this question in the retrieved passages."
                ),
                "sources": []
            }

        # Apply exact metric and requested-year checks.
        before_precision_filter = len(retrieved_chunks)
        if financial and (years or aliases):
            precise = select_year_and_metric_evidence(
                retrieved_chunks, years, aliases
            )

            if precise:
                retrieved_chunks = precise
            else:
                print(
                    "[EVIDENCE CHECK] No chunks passed exact metric/year "
                    "matching. Keeping scope-filtered evidence for "
                    "transparent model assessment."
                )

        print(
            f"[EVIDENCE FILTER] {before_precision_filter} chunks -> "
            f"{len(retrieved_chunks)} chunks."
        )

        # For a single FY, prefer the report whose filename corresponds
        # to that FY, while retaining comparative-year tables as support.
        if len(years) == 1:
            start_year, end_year = years[0].split("-")
            target_report = f"ar{start_year[-2:]}-{end_year}.pdf"
            # The filename convention is ar23-24.pdf for FY 2023-24.
            preferred = [
                c for c in retrieved_chunks
                if (c.get("filename") or "").lower() == target_report
            ]
            if preferred:
                others = [c for c in retrieved_chunks if c not in preferred]
                retrieved_chunks = preferred + others

        # Limit context after precision filtering, keeping report diversity.
        if len(years) >= 2:
            # Keep up to 3 best chunks from each report, not just global top-k.
            grouped = {}
            for chunk in retrieved_chunks:
                grouped.setdefault(chunk.get("filename", "unknown"), []).append(chunk)

            balanced = []
            for filename, report_chunks in grouped.items():
                report_chunks.sort(
                    key=lambda c: c.get("rerank_score", c.get("score", 0)),
                    reverse=True
                )
                balanced.extend(report_chunks[:3])
            retrieved_chunks = balanced
        else:
            # Retriever.retrieve() already returns the top-k ranked anchor
            # chunks PLUS their adjacent context chunks. Do not truncate that
            # expanded result back to top_k, or the neighbouring passages will
            # be discarded before they reach the LLM.
            adjacent_count = sum(
                1 for chunk in retrieved_chunks
                if chunk.get("is_adjacent_context", False)
            )

            if adjacent_count:
                print(
                    f"[CONTEXT LIMIT] Preserving {len(retrieved_chunks)} "
                    f"chunks, including {adjacent_count} adjacent context chunks."
                )
            else:
                retrieved_chunks = retrieved_chunks[:max(top_k, 5)]

        # Display selected evidence for debugging.
        print("\n" + "=" * 80)
        print("RETRIEVED CONTEXT")
        print("=" * 80)
        print("Total chunks retrieved:", len(retrieved_chunks))

        context_parts = []
        for index, chunk in enumerate(retrieved_chunks, start=1):
            print(f"\n--- CHUNK {index} ---")
            print("Document:", chunk.get("filename"))
            print("Page:", chunk.get("page"))
            print("Chunk ID:", chunk.get("chunk_id"))
            print("Content Type:", chunk.get("content_type"))
            print("Table ID:", chunk.get("table_id"))
            print("Reporting Scope:", chunk.get("reporting_scope"))
            print("Unit:", chunk.get("unit"))
            print("Reranking Score:", chunk.get("rerank_score"))
            print("\nText:")
            print(chunk.get("text", ""))

            context_parts.append(f"""
[EVIDENCE {index}]
Source Document: {chunk.get('filename', 'Unknown')}
PDF Page Number: {chunk.get('page', 'Unknown')}
Chunk ID: {chunk.get('chunk_id', 'Unknown')}
Content Type: {chunk.get('content_type', 'Unknown')}
Table ID: {chunk.get('table_id', 'Not specified')}
Reporting Scope: {chunk.get('reporting_scope', 'Not established')}
Unit: {chunk.get('unit', 'Not established')}

PASSAGE:
{chunk.get('text', '')}
""")

        context = f"""
USER QUESTION: {question}
REQUESTED REPORTING SCOPE: {scope}
REQUESTED FINANCIAL YEARS: {', '.join(years) if years else 'Not explicitly specified'}
REQUESTED METRIC ALIASES: {', '.join(aliases) if aliases else 'Not explicitly specified'}

IMPORTANT EVIDENCE RULES:
- Answer only the financial year(s) explicitly requested.
- Read table headers before selecting a number. Do not confuse FY'25 with FY'24.
- Do not substitute Total Income or Total Revenue for Revenue from Operations.
- Do not substitute EBITDA3 or another differently defined highlight for the EBIDTA/EBITDA row in the financial performance table.
- Keep ONGC Standalone and ONGC Group figures separate.
- For comparisons, report every requested financial year. If any year is missing, state which year could not be verified; do not invent or infer its figure.
- Preserve the unit shown in the source.
- Cite the source document and PDF page for each figure.
- If retrieved passages conflict or do not establish a figure, explain the limitation instead of guessing.

{chr(10).join(context_parts)}
"""

        print("\n" + "=" * 80)
        print("GENERATING ANSWER")
        print("=" * 80)

        # For financial questions, retain all verified FYs in comparisons.
        # Missing FY/scope combinations are marked, not used to reject the table.
        answer = None
        if financial and aliases and years and scope in ("group", "standalone", "both"):
            metric_label = aliases[0]

            if scope == "both":
                standalone_values = extract_financial_values(
                    retrieved_chunks, years, aliases, "standalone"
                )
                group_values = extract_financial_values(
                    retrieved_chunks, years, aliases, "group"
                )

                lines = [
                    f"Annual {metric_label} comparison for ONGC Standalone and ONGC Group:",
                    "",
                    "| Financial Year | ONGC Standalone | Standalone Source | ONGC Group | Group Source |",
                    "|---|---:|---|---:|---|",
                ]

                missing = []
                for year in years:
                    standalone_item = standalone_values.get(year)
                    group_item = group_values.get(year)

                    if standalone_item:
                        standalone_value = (
                            f"{standalone_item['value']} {standalone_item['unit']}"
                        )
                        standalone_source = (
                            f"{standalone_item['filename']}, PDF p. "
                            f"{standalone_item['page']}"
                        )
                    else:
                        standalone_value = "Not verified"
                        standalone_source = "Evidence not retrieved"
                        missing.append(f"Standalone FY {year}")

                    if group_item:
                        group_value = f"{group_item['value']} {group_item['unit']}"
                        group_source = (
                            f"{group_item['filename']}, PDF p. {group_item['page']}"
                        )
                    else:
                        group_value = "Not verified"
                        group_source = "Evidence not retrieved"
                        missing.append(f"Group FY {year}")

                    lines.append(
                        f"| FY {year} | {standalone_value} | {standalone_source} | "
                        f"{group_value} | {group_source} |"
                    )

                if missing:
                    lines.extend([
                        "",
                        "Could not verify: " + ", ".join(missing) + ".",
                        "Verified values are retained above. Missing values are "
                        "not inferred from another year, report, or reporting scope."
                    ])
                else:
                    lines.extend([
                        "",
                        "Standalone and Group values were extracted independently "
                        "from their respective reporting-scope sections."
                    ])

                answer = "\n".join(lines)

            else:
                exact_values = extract_financial_values(
                    retrieved_chunks, years, aliases, scope
                )
                scope_label = (
                    "ONGC Group" if scope == "group" else "ONGC Standalone"
                )

                if yoy_requested and len(years) >= 2:
                    answer = format_yoy_financial_answer(
                        exact_values, years, metric_label, scope_label
                    )
                else:
                    answer = format_deterministic_financial_answer(
                        exact_values, years, metric_label, scope_label
                    )

        if answer is None:
            answer = self.llm.generate(
                question=question,
                context=context,
                system_prompt=SYSTEM_PROMPT
            )

        sources = []
        seen_sources = set()

        for chunk in retrieved_chunks:
            source_key = (
                chunk.get("document_id"),
                chunk.get("page"),
                chunk.get("chunk_id"),
                chunk.get("content_type"),
                chunk.get("table_id")
            )

            if source_key in seen_sources:
                continue
            seen_sources.add(source_key)

            sources.append({
                "document_id": chunk.get("document_id"),
                "filename": chunk.get("filename"),
                "page": chunk.get("page"),
                "chunk_id": chunk.get("chunk_id"),
                "content_type": chunk.get("content_type"),
                "table_id": chunk.get("table_id"),
                "reporting_scope": chunk.get("reporting_scope"),
                "unit": chunk.get("unit"),
                "excerpt": chunk.get("text", "")
            })

        return {"answer": answer, "sources": sources}


# ==================================================
# INTERACTIVE TERMINAL
# ==================================================

def main():

    print("\n" + "=" * 65)
    print("       ONGC PRIVATE KNOWLEDGE ASSISTANT")
    print("=" * 65)
    print("\nInitializing RAG pipeline...")

    try:
        pipeline = RAGPipeline()
    except Exception as error:
        print("Pipeline initialization failed:", error)
        return

    print("\nAssistant ready!")
    print("Ask questions about ONGC annual reports.")
    print("Type 'exit' or 'quit' to close.")

    while True:
        print("\n" + "-" * 65)
        question = input("\nYou: ").strip()

        if question.lower() in ("exit", "quit"):
            print("\nThank you for using ONGC Knowledge Assistant!")
            break

        if not question:
            print("Please enter a question.")
            continue

        try:
            result = pipeline.ask(question)

            print("\n" + "=" * 65)
            print("ANSWER")
            print("=" * 65)
            print(result["answer"])

            print("\n" + "=" * 65)
            print("SOURCES")
            print("=" * 65)

            for index, source in enumerate(result["sources"], start=1):
                print(f"\n[{index}] {source['filename']}")
                print("Page:", source["page"])
                print("Chunk ID:", source["chunk_id"])
                print("Scope:", source["reporting_scope"])
                print("Type:", source["content_type"])
                print("Table ID:", source["table_id"])

        except Exception as error:
            print("\nError:", error)


if __name__ == "__main__":
    main()
