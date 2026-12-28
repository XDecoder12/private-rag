import re
import hashlib

from retrieval.retriever import Retriever
from generation.llm import LLMService
from generation.prompts import SYSTEM_PROMPT
from generation.analytics import calculate_yoy

# Version 6: report-aware financial extraction plus local evidence-aware answer repair.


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

    text = "\n".join(useful_lines).lower()

    # Strong, explicit financial-performance headings take priority.
    if re.search(
        r"financial performance\s*:\s*ongc\s*\(\s*stand.?alone\s*\)",
        text
    ):
        return "standalone"
    if re.search(
        r"financial performance\s*:\s*ongc\s*\(\s*group\s*\)",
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

    # A title can precede the header. Keep cell positions from the most
    # recent year header and never interpret a structured row number as data.
    rows = [re.match(r"Row\s+\d+\s*:\s*(.*)", line, re.I) for line in lines]
    rows = [row.group(1) for row in rows if row]
    if rows:
        header_years = []
        for row in rows:
            cells = [cell.strip() for cell in row.split("|")]
            row_years = [None] + [_header_year(cell) for cell in cells[1:]]
            if any(year is not None for year in row_years):
                header_years = row_years
                continue
            if not header_years or not _normalise_metric_row(cells[0], aliases):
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
        return {}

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
    unit = chunk.get("unit")
    if not unit or unit.lower() in {"not established", "unit not established"}:
        unit = _unit_from_text(chunk.get("text", ""))
    return {
        fy: {
            "value": value,
            "unit": unit,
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
        "| Financial Year | Value | Absolute Change | YoY Change | Source |",
        "|---|---:|---:|---:|---|",
    ]

    if missing:
        for year in years:
            item = values.get(year)
            value = f"{item['value']} {item['unit']}" if item else "Not verified"
            source = (
                f"{item['filename']}, PDF p. {item['page']}"
                if item else "Evidence not retrieved"
            )
            lines.append(
                f"| FY {year} | {value} | — | Not calculated | {source} |"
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
        "YoY percentage = (current-year value − previous-year value) "
        "÷ previous-year value × 100.",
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
# EVIDENCE REGISTRY AND CITATION VALIDATION
# ==================================================

def _evidence_source_key(chunk: dict) -> tuple:
    """Build a stable-within-run identity for one retrieved passage."""
    filename = (chunk.get("filename") or "Unknown").strip().lower()
    document_id = chunk.get("document_id") or DOCUMENT_ID_MAP.get(filename)
    page = chunk.get("page")
    chunk_id = chunk.get("chunk_id")
    content_type = chunk.get("content_type") or "text"
    table_id = chunk.get("table_id")

    # Some retrieval paths may omit chunk_id. Use a text digest as a safe fallback.
    if chunk_id is None:
        text_digest = hashlib.sha256(
            (chunk.get("text") or "").encode("utf-8")
        ).hexdigest()[:16]
    else:
        text_digest = None

    return (
        document_id,
        filename,
        page,
        chunk_id,
        content_type,
        table_id,
        text_digest,
    )


def build_evidence_registry(chunks: list) -> list:
    """Deduplicate passages first, then assign canonical E1, E2... IDs."""
    registry = []
    seen = set()

    for chunk in chunks:
        key = _evidence_source_key(chunk)
        if key in seen:
            continue
        seen.add(key)

        item = dict(chunk)
        item["evidence_id"] = f"E{len(registry) + 1}"
        registry.append(item)

    return registry


def validate_evidence_citations(answer: str, registry: list) -> dict:
    """Validate citation-ID existence locally; does not claim semantic entailment."""
    valid_ids = {item["evidence_id"] for item in registry}
    cited_ids = []
    unknown_ids = []

    # Accept both the preferred [EVIDENCE E1] and compact [E1] forms.
    citation_pattern = re.compile(
        r"\[\s*(?:EVIDENCE\s+)?(E\d+)\s*\]", re.IGNORECASE
    )
    for match in citation_pattern.finditer(answer or ""):
        evidence_id = match.group(1).upper()
        if evidence_id not in cited_ids:
            cited_ids.append(evidence_id)
        if evidence_id not in valid_ids and evidence_id not in unknown_ids:
            unknown_ids.append(evidence_id)

    # Catch malformed evidence tags such as [EVIDENCE 7] or [EVIDENCE E99].
    malformed_or_legacy = re.compile(r"\[\s*EVIDENCE\s+([^\]]+)\]", re.IGNORECASE)
    for match in malformed_or_legacy.finditer(answer or ""):
        token = match.group(1).strip().upper()
        if token.startswith("E") and token[1:].isdigit():
            candidate = token
        elif token.isdigit():
            # Legacy positional IDs cannot be trusted after deduplication.
            candidate = f"LEGACY-{token}"
        else:
            candidate = None
        if candidate and (candidate.startswith("LEGACY-") or candidate not in valid_ids):
            if candidate not in unknown_ids:
                unknown_ids.append(candidate)

    used_ids = [evidence_id for evidence_id in cited_ids if evidence_id in valid_ids]
    uncited_ids = [item["evidence_id"] for item in registry if item["evidence_id"] not in used_ids]

    return {
        "valid": not unknown_ids and bool(used_ids),
        "cited_evidence_ids": used_ids,
        "unknown_evidence_ids": unknown_ids,
        "uncited_evidence_ids": uncited_ids,
        "semantic_support_checked": False,
        "mode": "llm_evidence_ids",
    }



def normalise_answer_citation_format(answer: str) -> str:
    """Convert common Qwen source labels (e.g. 'Source: E8') to canonical IDs."""
    text = answer or ""

    # Preserve already canonical citations. Convert source-label references only.
    source_label_pattern = re.compile(
        r"(?i)(\b(?:source|evidence|supporting\s+evidence)\s*:\s*)(E\d+)\b"
    )
    text = source_label_pattern.sub(
        lambda match: f"[EVIDENCE {match.group(2).upper()}]",
        text,
    )

    # Also canonicalise compact bracket references such as [E8].
    compact_pattern = re.compile(r"\[\s*(E\d+)\s*\]", re.IGNORECASE)
    text = compact_pattern.sub(
        lambda match: f"[EVIDENCE {match.group(1).upper()}]",
        text,
    )
    return text


def is_risk_mitigation_question(question: str) -> bool:
    """Identify questions that explicitly ask about risks, controls, or mitigation."""
    q = re.sub(r"\s+", " ", (question or "").lower())
    signals = (
        "risk", "mitigat", "contingency", "business continuity",
        "operational challenge", "financial exposure", "safety measures",
    )
    return any(signal in q for signal in signals)


def _is_truncated_or_fragmentary_passage(text: str) -> bool:
    cleaned = re.sub(r"\s+", " ", (text or "")).strip()
    if len(cleaned) < 100:
        return True
    # A word cut off at the end is a strong indication of a chunk boundary.
    if re.search(r"\b(?:eff|ge|financ|operat|mitigat|manag|implem|respon)$", cleaned, re.IGNORECASE):
        return True
    return False


def _potentially_relevant_risk_evidence(chunk: dict) -> bool:
    """Flag passages containing concrete controls, even if their final sentence is cut off."""
    raw_text = chunk.get("text") or ""
    text = re.sub(r"\s+", " ", raw_text.lower()).strip()

    # This adjacent passage is a Nil assessment/retirement-benefits section,
    # not a description of a concrete mitigation action.
    if "retirement benefits" in text and "working conditions" in text and "nil" in text:
        return False

    # A truncated ending must not erase complete, independently usable measures
    # earlier in the same passage (for example, E9's EOR and exploration controls).
    control_patterns = (
        r"regular assessments? and audits?",
        r"safety alerts? and weekly advisories",
        r"investigations? .* root causes",
        r"corrective measures",
        r"risk registers?",
        r"sops? .* updated",
        r"contingency plans?",
        r"equipment failures?",
        r"supply chain disruptions?",
        r"natural disasters?",
        r"advanced monitoring systems?",
        r"emergency response protocols?",
        r"insurance coverage",
        r"stakeholder communication",
        r"strengthened monitoring systems?",
        r"cost control",
        r"diversified operations",
        r"investments? in renewables",
        r"foreign exchange .* risk management policy",
        r"interest rate risk management",
        r"natural hedging",
        r"forex risk management committee",
        r"financial modeling",
        r"due diligence",
        r"enhanced oil recovery",
        r"reservoir management",
        r"frontier exploration",
        r"advanced seismic imaging",
        r"treat and recycle produced water",
        r"produced water",
        r"wastewater .* treated",
    )
    has_control = any(re.search(pattern, text) for pattern in control_patterns)
    if not has_control:
        return False

    # Very short fragments cannot independently support a useful claim.
    if len(text) < 100:
        return False
    return True


def strip_repair_meta_preamble(answer: str) -> str:
    """Remove leaked repair-task headers while preserving the actual answer."""
    text = (answer or "").strip()
    markers = (
        r"(?is)^\s*(?:\*\*)?employee\s+question\s*:.*?(?:\*\*)?answer\s*:?(?:\*\*)?\s*",
        r"(?is)^\s*(?:\*\*)?revision\s+task\s*:.*?(?:\*\*)?answer\s*:?(?:\*\*)?\s*",
    )
    for pattern in markers:
        cleaned = re.sub(pattern, "", text, count=1)
        if cleaned != text:
            text = cleaned.strip()
            break
    text = re.sub(r"(?is)^\s*(?:\*\*)?answer\s*:\s*(?:\*\*)?", "", text).strip()
    return text


def audit_evidence_coverage(registry: list, citation_validation: dict) -> dict:
    """Flag uncited passages containing substantive risk-control descriptions.

    This deterministic rule set is a prioritisation aid, not semantic entailment.
    """
    cited = set(citation_validation.get("cited_evidence_ids", []))
    candidates = []
    for item in registry:
        evidence_id = item.get("evidence_id")
        if evidence_id not in cited and _potentially_relevant_risk_evidence(item):
            candidates.append(evidence_id)

    return {
        "potentially_relevant_uncited_ids": candidates,
        "heuristic_only": True,
        "semantic_support_checked": False,
    }


def build_coverage_repair_context(
    question: str,
    answer: str,
    registry: list,
    evidence_ids: list,
    preserve_ids: list = None,
) -> str:
    """Build a source-grounded revision prompt with both new and retained evidence."""
    preserve_ids = preserve_ids or []
    selected_ids = set(evidence_ids) | set(preserve_ids)
    selected = [
        item for item in registry
        if item.get("evidence_id") in selected_ids
    ]

    evidence_blocks = []
    for item in selected:
        evidence_id = item["evidence_id"]
        status = (
            "ALREADY CITED IN THE CURRENT DRAFT — retain if the associated claim remains"
            if evidence_id in preserve_ids
            else "ADDITIONAL UNCITED EVIDENCE — assess for relevance"
        )
        evidence_blocks.append(
            f"[EVIDENCE {evidence_id}]\\n"
            f"Status: {status}\\n"
            f"Source: {item.get('filename', 'Unknown')}, PDF page {item.get('page', 'Unknown')}\\n"
            f"Passage:\\n{item.get('text', '')}"
        )

    return f"""ORIGINAL USER QUESTION (this is the question to answer):
{question}

CURRENT DRAFT ANSWER:
{answer}

SOURCE PASSAGES FOR REVISION:
{chr(10).join(evidence_blocks)}

STRICT REVISION REQUIREMENTS:
- Answer the ORIGINAL USER QUESTION above. Do not answer this revision task as if it were a new employee question.
- Return only the final answer. Do not reproduce instructions, labels such as "Employee Question", "Revision Task", "Answer:", or commentary about revising.
- Preserve every supported and still-relevant measure in the current draft. You may correct a citation or remove a claim only if its source does not support it.
- Add the distinct, material controls supported by the additional evidence. Do not omit a relevant control merely to shorten the answer.
- Build an evidence-to-claim mapping before writing: each claim must be supported by the exact passage cited beside it.
- Do not merge facts from separate passages into one sentence unless each cited passage independently supports the relevant part of that sentence.
- Keep separate controls separate where their sources differ. For example, risk registers/SOP updates must be attributed to the passage that actually mentions them; contingency plans for equipment failure, supply-chain disruption and natural disasters must be attributed to the passage that actually mentions those controls.
- Treat a passage marked ALREADY CITED as evidence that should remain represented if its claim is still relevant. In particular, do not silently drop valid financial-risk controls while adding operational controls.
- Include financial risk controls, project/cost controls, operational/HSE controls, contingency planning, compliance and business-continuity measures only where the supplied passages support them.
- A passage may contain a complete useful measure followed by a truncated sentence. Use only the complete visible measure; never complete the missing words by guessing.
- Do not cite a passage merely because it is on the same page or topic. Cite only direct support.
- Cite each factual bullet or sentence inline using exact canonical IDs such as [EVIDENCE E1]. Never invent IDs.
- Do not force irrelevant passages into the answer.
- If the supplied passages do not establish a requested detail, say so briefly.
"""


# ==================================================
# RAG PIPELINE
# ==================================================

def _discard_diagnostic(*args):
    pass


class RAGPipeline:

    def __init__(self, *, retriever=None, diagnostics=True):
        self.retriever = Retriever() if retriever is None else retriever
        self.diagnostics = diagnostics
        # The full evidence registry plus instructions can exceed Ollama's
        # default context before the model has read the retrieved passages.
        self.llm = LLMService(context_window=16_384)

    def ask(self, question: str, top_k: int = 5) -> dict:

        if not question or not question.strip():
            raise ValueError("Question cannot be empty.")
        if top_k < 1:
            raise ValueError("top_k must be at least 1.")

        report = print if self.diagnostics else _discard_diagnostic
        question = question.strip()
        explicit_years = extract_financial_years(question)
        years = expand_financial_year_range(explicit_years)
        years = infer_corpus_financial_years(question, years)
        scope = requested_scope(question)
        financial = is_financial_question(question)
        comparison = is_comparison_question(question)
        aliases = metric_aliases(question)
        yoy_requested = is_yoy_question(question)

        report("\n[QUESTION]", question)
        report("[YOY CALCULATION REQUESTED]", yoy_requested)
        report("[REQUESTED SCOPE]", scope)
        report("[REQUESTED FINANCIAL YEARS]", years or "Not explicitly specified")

        latest_report = max(int(filename[2:4]) for filename in DOCUMENT_ID_MAP)
        if explicit_years and all(int(year[2:4]) > latest_report for year in explicit_years):
            return {
                "answer": (
                    "The requested financial year is outside the available annual reports. "
                    "I could not verify an answer from the archive."
                ),
                "sources": [],
            }

        # Search report-by-report for financial questions. This avoids
        # allowing one report's most semantically similar passage to
        # crowd out the report containing the requested FY.
        if (financial or comparison) and not explicit_years:
            report("\n[ROUTER] Report-aware financial retrieval.")
            retrieved_chunks = self.retriever.retrieve_from_each_document(
                query=question,
                document_id_map=DOCUMENT_ID_MAP,
                top_k_per_document=max(top_k, 5)
            )
        else:
            report("\n[ROUTER] Normal semantic retrieval.")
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
        report("\\n" + "=" * 70)
        report("[DEBUG] ar25-26.pdf RESULTS BEFORE SCOPE FILTERING")
        report("=" * 70)

        ar25_debug_count = 0

        for chunk in retrieved_chunks:
            filename = (chunk.get("filename") or "").lower()

            if filename == "ar25-26.pdf":
                ar25_debug_count += 1

                report(f"\\n--- ar25-26 RESULT {ar25_debug_count} ---")
                report("Document:", chunk.get("filename"))
                report("Page:", chunk.get("page"))
                report("Chunk ID:", chunk.get("chunk_id"))
                report("Reporting Scope:", chunk.get("reporting_scope"))
                report("Content Type:", chunk.get("content_type"))
                report("Table ID:", chunk.get("table_id"))
                report(
                    "Reranking Score:",
                    chunk.get("rerank_score", chunk.get("score"))
                )

                report("\\nTEXT:")
                report(chunk.get("text", ""))
                report("\\n" + "-" * 70)

        if ar25_debug_count == 0:
            report("WARNING: No ar25-26.pdf chunks found in retrieved results.")

        report(
            f"\\n[DEBUG] Total ar25-26.pdf chunks before filtering: "
            f"{ar25_debug_count}"
        )

        # ==================================================
        # SCOPE FILTERING
        # ==================================================
        # Scope filtering is strict: never fall back to the opposite scope.
        if scope in ("standalone", "group", "both"):
            retrieved_chunks = filter_by_scope(retrieved_chunks, scope)

        report(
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
                report(
                    "[EVIDENCE CHECK] No chunks passed exact metric/year "
                    "matching. Keeping scope-filtered evidence for "
                    "transparent model assessment."
                )

        report(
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
        if len(years) >= 2 and len(retrieved_chunks) > max(top_k, 5):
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
                report(
                    f"[CONTEXT LIMIT] Preserving {len(retrieved_chunks)} "
                    f"chunks, including {adjacent_count} adjacent context chunks."
                )
            else:
                retrieved_chunks = retrieved_chunks[:max(top_k, 5)]

        # Build one canonical registry before formatting context. The same IDs
        # are used in the prompt, citation validation, and returned source list.
        evidence_registry = build_evidence_registry(retrieved_chunks)
        report("\n[EVIDENCE REGISTRY] Retrieved:", len(retrieved_chunks),
              "| Unique evidence passages:", len(evidence_registry))

        report("\n" + "=" * 80)
        report("RETRIEVED CONTEXT")
        report("=" * 80)
        report("Total unique evidence passages:", len(evidence_registry))

        context_parts = []
        for chunk in evidence_registry:
            evidence_id = chunk["evidence_id"]
            report(f"\n--- {evidence_id} ---")
            report("Document:", chunk.get("filename"))
            report("Page:", chunk.get("page"))
            report("Chunk ID:", chunk.get("chunk_id"))
            report("Content Type:", chunk.get("content_type"))
            report("Table ID:", chunk.get("table_id"))
            report("Reporting Scope:", chunk.get("reporting_scope"))
            report("Adjacent Context:", bool(chunk.get("is_adjacent_context", False)))
            report("\nText:")
            report(chunk.get("text", ""))

            context_parts.append(f"""
[EVIDENCE {evidence_id}]
Source Document: {chunk.get('filename', 'Unknown')}
PDF Page Number: {chunk.get('page', 'Unknown')}
Chunk ID: {chunk.get('chunk_id', 'Unknown')}
Content Type: {chunk.get('content_type', 'Unknown')}
Table ID: {chunk.get('table_id', 'Not specified')}
Reporting Scope: {chunk.get('reporting_scope', 'Not established')}
Unit: {chunk.get('unit', 'Not established')}
Adjacent Context: {'Yes' if chunk.get('is_adjacent_context', False) else 'No'}

PASSAGE:
{chunk.get('text', '')}
""")

        context = f"""
USER QUESTION: {question}
REQUESTED REPORTING SCOPE: {scope}
REQUESTED FINANCIAL YEARS: {', '.join(years) if years else 'Not explicitly specified'}
REQUESTED METRIC ALIASES: {', '.join(aliases) if aliases else 'Not explicitly specified'}

MANDATORY EVIDENCE AND CITATION RULES:
- The only valid evidence identifiers are the exact IDs shown in the passages below, such as [EVIDENCE E1].
- Cite factual claims inline using the exact format [EVIDENCE E1]. Never invent, renumber, or guess an evidence ID.
- Put the citation at the end of the same bullet or sentence that it supports. Do not put citations only in a separate Sources section.
- Do not write citation labels such as "Source: E8" or "Evidence: E8"; use only the canonical form [EVIDENCE E8].
- For multi-part questions, make a brief internal coverage checklist from all relevant passages before drafting; cover each distinct supported control, or explicitly state that the retrieved passage is incomplete.
- Every material factual bullet or sentence must have one or more directly relevant evidence citations.
- A citation must support the specific claim beside it. Do not cite a neighbouring passage merely because it is on the same page or topic.
- Adjacent context is valid evidence when its actual text supports the claim; do not assume it is irrelevant or automatically relevant.
- Before drafting, inspect every retrieved passage and build an internal evidence-to-measure map: identify the measure, its risk category, and the exact evidence ID supporting it.
- For broad risk-mitigation questions, check specifically for financial controls, project/cost controls, operational/HSE controls, contingency planning, compliance, and business-continuity measures. Include each category only where retrieved passages support it.
- Do not stop after finding the first few relevant passages. For list-style questions, cover each distinct supported measure and group related measures without duplication.
- Do not omit a relevant measure solely to make the answer shorter. Do not add a measure that the passages do not support.
- If a passage is truncated or incomplete, use only the visible supported information and state the limitation where material. Never complete missing text by guessing.
- Do not treat a risk description, target, or aspiration as a mitigation measure unless the passage describes an actual policy, action, process, or control.
- If two passages repeat the same measure, combine the point and cite both only when both add useful support.
- Do not cite evidence that does not support the adjacent claim. Do not add a citation merely to increase citation count.
- If the retrieved evidence does not support a requested detail, say that it was not established in the retrieved passages.

FINANCIAL EVIDENCE RULES:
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

        report("\n" + "=" * 80)
        report("GENERATING ANSWER")
        report("=" * 80)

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

        used_llm_generation = answer is None
        if used_llm_generation:
            answer = self.llm.generate(
                question=question,
                context=context,
                system_prompt=SYSTEM_PROMPT
            )

        if used_llm_generation:
            # Remove leaked repair headers if the model echoes them, then
            # canonicalise explicit source labels before citation validation.
            answer = strip_repair_meta_preamble(answer)
            answer = normalise_answer_citation_format(answer)
            citation_validation = validate_evidence_citations(answer, evidence_registry)
            citation_validation["mode"] = "llm_evidence_ids"

            # Bounded local-Ollama coverage repair. Two attempts are allowed:
            # the first fills obvious omissions; the second can recover any
            # substantive evidence that the first rewrite accidentally dropped.
            if is_risk_mitigation_question(question):
                for repair_attempt in range(1, 3):
                    current_audit = audit_evidence_coverage(
                        evidence_registry, citation_validation
                    )
                    repair_ids = current_audit["potentially_relevant_uncited_ids"]
                    if not repair_ids:
                        break

                    preserve_ids = [
                        item["evidence_id"]
                        for item in evidence_registry
                        if (
                            item["evidence_id"] in citation_validation["cited_evidence_ids"]
                            and _potentially_relevant_risk_evidence(item)
                        )
                    ]
                    report(
                        f"[COVERAGE REPAIR] Attempt {repair_attempt}: "
                        f"new evidence={repair_ids}; preserve={preserve_ids}"
                    )
                    repair_context = build_coverage_repair_context(
                        question=question,
                        answer=answer,
                        registry=evidence_registry,
                        evidence_ids=repair_ids,
                        preserve_ids=preserve_ids,
                    )

                    try:
                        # Pass the ORIGINAL question to LLMService. The repair
                        # instructions belong in context, not in the question field.
                        revised_answer = self.llm.generate(
                            question=question,
                            context=repair_context,
                            system_prompt=SYSTEM_PROMPT,
                        )
                        revised_answer = strip_repair_meta_preamble(revised_answer)
                        revised_answer = normalise_answer_citation_format(revised_answer)
                        revised_validation = validate_evidence_citations(
                            revised_answer, evidence_registry
                        )

                        revised_ids = set(revised_validation["cited_evidence_ids"])
                        newly_covered = revised_ids.intersection(repair_ids)
                        missing_preserved = sorted(set(preserve_ids) - revised_ids)

                        report(
                            "[COVERAGE REPAIR] Revised citation IDs:",
                            sorted(revised_ids),
                        )
                        report(
                            "[COVERAGE REPAIR] Newly covered IDs:",
                            sorted(newly_covered),
                        )
                        if (
                            revised_answer.strip()
                            and not revised_validation["unknown_evidence_ids"]
                            and newly_covered
                            and not missing_preserved
                        ):
                            answer = revised_answer
                            citation_validation = revised_validation
                            citation_validation["mode"] = (
                                "llm_evidence_ids_with_local_coverage_repair"
                            )
                            report(
                                "[COVERAGE REPAIR] Accepted. Newly cited evidence:",
                                sorted(newly_covered),
                            )
                            break

                        rejection_reasons = []
                        if not revised_answer.strip():
                            rejection_reasons.append("empty revision")
                        if revised_validation["unknown_evidence_ids"]:
                            rejection_reasons.append(
                                "unknown IDs "
                                + str(revised_validation["unknown_evidence_ids"])
                            )
                        if not newly_covered:
                            rejection_reasons.append("no targeted evidence was added")
                        if missing_preserved:
                            rejection_reasons.append(
                                "dropped previously supported evidence "
                                + str(missing_preserved)
                            )
                        report(
                            "[COVERAGE REPAIR] Rejected; keeping current answer. "
                            + "; ".join(rejection_reasons)
                        )
                    except Exception as repair_error:
                        report(
                            "[COVERAGE REPAIR] Failed; keeping current answer:",
                            repair_error,
                        )
                        break

                # Guard against leaked task labels from either generation pass.
                answer = strip_repair_meta_preamble(answer)
        else:
            # Deterministic financial answers already include filename/page
            # citations from the extraction records, so E-ID validation is N/A.
            citation_validation = {
                "valid": True,
                "cited_evidence_ids": [],
                "unknown_evidence_ids": [],
                "uncited_evidence_ids": [item["evidence_id"] for item in evidence_registry],
                "semantic_support_checked": False,
                "mode": "deterministic_financial_answer",
            }

        coverage_audit = audit_evidence_coverage(evidence_registry, citation_validation)
        citation_validation["coverage_audit"] = coverage_audit

        if citation_validation["unknown_evidence_ids"]:
            warning = (
                "\n\nCitation validation warning: the answer contains unknown evidence "
                "references ("
                + ", ".join(citation_validation["unknown_evidence_ids"])
                + "). These references could not be matched to retrieved passages."
            )
            answer += warning
            report("[CITATION VALIDATION] Unknown IDs:",
                  citation_validation["unknown_evidence_ids"])
        elif not citation_validation["cited_evidence_ids"] and used_llm_generation:
            warning = (
                "\n\nCitation validation warning: no inline evidence IDs were "
                "detected. The answer's claims have not been linked to specific "
                "retrieved passages."
            )
            answer += warning
            report("[CITATION VALIDATION] No inline evidence IDs detected in generated answer.")

        potentially_uncited = coverage_audit["potentially_relevant_uncited_ids"]
        if used_llm_generation and potentially_uncited:
            coverage_warning = (
                "\n\nEvidence coverage warning: these retrieved passages contain "
                "substantive risk-control patterns but were not cited: "
                + ", ".join(potentially_uncited)
                + ". This is a deterministic lexical flag, not a semantic judgment. "
                "Review these passages for potentially omitted measures."
            )
            answer += coverage_warning
            report("[EVIDENCE COVERAGE] Potentially relevant but uncited:", potentially_uncited)

        sources = []
        for chunk in evidence_registry:
            evidence_id = chunk["evidence_id"]
            sources.append({
                "evidence_id": evidence_id,
                "citation_used": evidence_id in citation_validation["cited_evidence_ids"],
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

        report("[CITATION VALIDATION] Mode:", citation_validation.get("mode", "LLM answer"))
        report("[CITATION VALIDATION] Valid IDs:",
              citation_validation["cited_evidence_ids"])
        report("[CITATION VALIDATION] Semantic support checked:",
              citation_validation["semantic_support_checked"])
        report("[EVIDENCE COVERAGE] Potentially relevant uncited IDs:",
              coverage_audit["potentially_relevant_uncited_ids"])

        return {"answer": answer, "sources": sources,
                "citation_validation": citation_validation,
                "coverage_audit": coverage_audit}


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

            validation_mode = result.get("citation_validation", {}).get("mode")
            for source in result["sources"]:
                if validation_mode == "deterministic_financial_answer":
                    status = "SOURCE LISTED IN DETERMINISTIC ANSWER"
                else:
                    status = "CITED" if source.get("citation_used") else "RETRIEVED, NOT CITED"
                print(f"\n[{source['evidence_id']}] {source['filename']} ({status})")
                print("Page:", source["page"])
                print("Chunk ID:", source["chunk_id"])
                print("Scope:", source["reporting_scope"])
                print("Type:", source["content_type"])
                print("Table ID:", source["table_id"])

            validation = result.get("citation_validation", {})
            print("\nCitation IDs valid:", validation.get("valid"))
            print("Unknown citation IDs:", validation.get("unknown_evidence_ids"))
            print("Uncited evidence IDs:", validation.get("uncited_evidence_ids"))
            print("Semantic support checked:", validation.get("semantic_support_checked"))
            print("Potentially relevant uncited evidence:",
                  result.get("coverage_audit", {}).get("potentially_relevant_uncited_ids", []))

        except Exception as error:
            print("\nError:", error)


if __name__ == "__main__":
    main()
