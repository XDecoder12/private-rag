
from retrieval.retriever import Retriever
from generation.llm import LLMService
from generation.prompts import SYSTEM_PROMPT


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
# QUESTION ROUTER
# ==================================================

def is_comparison_question(question: str) -> bool:

    question_lower = question.lower()

    keywords = [
        "across years",
        "across all years",
        "across all five",
        "each year",
        "every year",
        "year by year",
        "over the years",
        "historical trend",
        "historical comparison",
        "year-on-year",
        "year on year",
        "from year to year",
        "across financial years"
    ]

    return any(
        keyword in question_lower
        for keyword in keywords
    )


def requested_scope(question: str) -> str:
    """
    Identify the reporting scope requested.

    Returns:
        both
        standalone
        group
        any
    """

    q = question.lower()

    asks_standalone = (
        "standalone" in q
        or "stand-alone" in q
    )

    asks_group = (
        "ongc group" in q
        or "consolidated" in q
        or "group pat" in q
        or "group revenue" in q
    )

    if asks_standalone and asks_group:
        return "both"

    if asks_standalone:
        return "standalone"

    if asks_group:
        return "group"

    return "any"


# ==================================================
# REPORTING SCOPE NORMALISATION
# ==================================================

def normalise_scope(value) -> str:

    if not value:
        return "unknown"

    value = str(value).lower()

    if "standalone" in value or "stand-alone" in value:
        return "standalone"

    if "group" in value or "consolidated" in value:
        return "group"

    return "unknown"


# ==================================================
# SCOPE-AWARE EVIDENCE FILTER
# ==================================================

def filter_by_scope(chunks: list, scope: str) -> list:
    """
    Filter retrieved evidence according to the requested
    reporting scope.

    For 'both', retain only explicitly labelled structured
    Standalone and Group tables.

    For a single scope, remove explicitly opposite-scope
    evidence and retain matching evidence.
    """

    # ----------------------------------------------
    # BOTH STANDALONE AND GROUP
    # ----------------------------------------------

    if scope == "both":

        matching = [
            chunk
            for chunk in chunks
            if (
                chunk.get("content_type") == "table"
                and normalise_scope(
                    chunk.get("reporting_scope")
                ) in ("standalone", "group")
            )
        ]

        print(
            "[SCOPE FILTER] Retaining explicitly labelled "
            "Standalone and Group tables."
        )

        if matching:
            return matching

        print(
            "[SCOPE FILTER] No explicitly labelled comparison "
            "tables found. Using original retrieval."
        )

        return chunks

    # ----------------------------------------------
    # NO EXPLICIT SCOPE
    # ----------------------------------------------

    if scope not in ("standalone", "group"):
        return chunks

    opposite_scope = (
        "group" if scope == "standalone" else "standalone"
    )

    matching = []

    for chunk in chunks:

        metadata_scope = normalise_scope(
            chunk.get("reporting_scope")
        )

        text = chunk.get("text", "").lower()

        # Keep explicitly matching metadata.
        if metadata_scope == scope:
            matching.append(chunk)
            continue

        # Exclude explicitly opposite metadata.
        if metadata_scope == opposite_scope:
            continue

        # For unlabelled text, require explicit scope
        # identification without opposite-scope wording.
        has_requested_scope = scope in text
        has_opposite_scope = opposite_scope in text

        if has_requested_scope and not has_opposite_scope:
            matching.append(chunk)

    if matching:
        return matching

    print(
        f"[SCOPE FILTER] No confidently labelled "
        f"{scope} evidence found. Using original retrieval."
    )

    return chunks


# ==================================================
# RAG PIPELINE
# ==================================================

class RAGPipeline:

    def __init__(self):

        self.retriever = Retriever()
        self.llm = LLMService()

    # ----------------------------------------------
    # MAIN QUESTION HANDLER
    # ----------------------------------------------

    def ask(self, question: str, top_k: int = 5) -> dict:

        if not question or not question.strip():
            raise ValueError("Question cannot be empty.")

        if top_k < 1:
            raise ValueError("top_k must be at least 1.")

        question = question.strip()

        print("\n[QUESTION]", question)

        scope = requested_scope(question)

        print("[REQUESTED SCOPE]", scope)

        # ==========================================
        # STEP 1: RETRIEVAL
        # ==========================================

        if is_comparison_question(question):

            print("\n[ROUTER] Cross-year comparison detected.")
            print("[RETRIEVAL] Searching each annual report.")

            retrieved_chunks = (
                self.retriever.retrieve_from_each_document(
                    query=question,
                    document_id_map=DOCUMENT_ID_MAP,
                    top_k_per_document=3
                )
            )

        else:

            print("\n[ROUTER] Normal question detected.")
            print(
                "[RETRIEVAL] Using semantic and keyword reranking."
            )

            retrieved_chunks = self.retriever.retrieve(
                query=question,
                top_k=top_k
            )

        # ==========================================
        # STEP 2: HANDLE EMPTY RETRIEVAL
        # ==========================================

        if not retrieved_chunks:

            print("\n[RETRIEVAL] No relevant passages found.")

            return {
                "answer": (
                    "I could not find relevant information "
                    "in the available documents."
                ),
                "sources": []
            }

        # ==========================================
        # STEP 3: SCOPE FILTERING
        # ==========================================

        original_count = len(retrieved_chunks)

        if scope in ("standalone", "group", "both"):

            retrieved_chunks = filter_by_scope(
                retrieved_chunks,
                scope
            )

        print(
            f"[SCOPE FILTER] {original_count} chunks "
            f"reduced to {len(retrieved_chunks)}."
        )

        if not retrieved_chunks:

            return {
                "answer": (
                    "The requested reporting scope could not "
                    "be established from the retrieved documents."
                ),
                "sources": []
            }

        # ==========================================
        # STEP 4: DISPLAY RETRIEVED CONTEXT
        # ==========================================

        print("\n" + "=" * 80)
        print("RETRIEVED CONTEXT")
        print("=" * 80)

        print("Total chunks retrieved:", len(retrieved_chunks))

        for index, chunk in enumerate(
            retrieved_chunks,
            start=1
        ):

            print(f"\n--- CHUNK {index} ---")

            print("Document:", chunk.get("filename"))
            print("Page:", chunk.get("page"))
            print("Chunk ID:", chunk.get("chunk_id"))
            print("Content Type:", chunk.get("content_type"))
            print("Table ID:", chunk.get("table_id"))
            print("Reporting Scope:", chunk.get("reporting_scope"))
            print("Unit:", chunk.get("unit"))

            print(
                "Vector Score:",
                round(
                    chunk.get(
                        "vector_score",
                        chunk.get("score", 0)
                    ),
                    4
                )
            )

            print(
                "Keyword Score:",
                chunk.get("keyword_score")
            )

            print(
                "Metric Score:",
                chunk.get("metric_score")
            )

            print(
                "Year Score:",
                chunk.get("year_score")
            )

            print(
                "Final Reranking Score:",
                chunk.get("rerank_score")
            )

            print("\nText:")
            print(chunk.get("text", ""))

        # ==========================================
        # STEP 5: BUILD LLM CONTEXT
        # ==========================================

        context_parts = []

        for index, chunk in enumerate(
            retrieved_chunks,
            start=1
        ):

            source = f"""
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
"""

            context_parts.append(source)

        context = "\n\n".join(context_parts)

        # ==========================================
        # STEP 6: GENERATE ANSWER
        # ==========================================

        print("\n" + "=" * 80)
        print("GENERATING ANSWER")
        print("=" * 80)

        answer = self.llm.generate(
            question=question,
            context=context,
            system_prompt=SYSTEM_PROMPT
        )

        # ==========================================
        # STEP 7: COLLECT UNIQUE SOURCES
        # ==========================================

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

        # ==========================================
        # STEP 8: RETURN RESULT
        # ==========================================

        return {
            "answer": answer,
            "sources": sources
        }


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

            print(
                "\nThank you for using ONGC Knowledge Assistant!"
            )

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

            for index, source in enumerate(
                result["sources"],
                start=1
            ):

                print(f"\n[{index}] {source['filename']}")
                print("Page:", source["page"])
                print("Chunk ID:", source["chunk_id"])
                print("Scope:", source["reporting_scope"])
                print("Type:", source["content_type"])
                print("Table ID:", source["table_id"])

        except Exception as error:

            print("\nError:", error)


# ==================================================
# ENTRY POINT
# ==================================================

if __name__ == "__main__":
    main()
