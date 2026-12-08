
def chunk_pages(
    pages: list[dict],
    chunk_size: int = 1500,
    overlap: int = 250
) -> list[dict]:

    if chunk_size <= 0:
        raise ValueError("Chunk size must be greater than zero.")

    if overlap < 0 or overlap >= chunk_size:
        raise ValueError("Invalid overlap value.")

    chunks = []
    chunk_id = 0
    step = chunk_size - overlap

    for page_data in pages:

        page_number = page_data.get("page")
        text = page_data.get("text", "").strip()

        # =========================================
        # 1. NORMAL TEXT CHUNKING
        # =========================================

        if text:

            start = 0

            while start < len(text):

                chunk_text = text[
                    start:start + chunk_size
                ].strip()

                if chunk_text:

                    chunks.append({
                        "chunk_id": chunk_id,
                        "page": page_number,
                        "content_type": "text",
                        "reporting_scope": None,
                        "unit": None,
                        "text": chunk_text
                    })

                    chunk_id += 1

                start += step

        # =========================================
        # 2. STRUCTURED TABLE CHUNKING
        # =========================================

        tables = page_data.get("tables", [])
        table_metadata = page_data.get("table_metadata", [])

        for table_index, table in enumerate(tables):

            if not table:
                continue

            # Match metadata with its corresponding table.
            metadata = (
                table_metadata[table_index]
                if table_index < len(table_metadata)
                else {}
            )

            reporting_scope = metadata.get("reporting_scope")
            unit = metadata.get("unit")
            bbox = metadata.get("bbox")

            formatted_rows = []

            for row_index, row in enumerate(table):

                cells = [
                    str(cell).strip()
                    if cell is not None else ""
                    for cell in row
                ]

                if not any(cells):
                    continue

                formatted_rows.append(
                    f"Row {row_index + 1}: "
                    + " | ".join(cells)
                )

            if not formatted_rows:
                continue

            table_id = (
                f"page_{page_number}_table_{table_index + 1}"
            )

            header = (
                "STRUCTURED TABLE\n"
                f"Page: {page_number}\n"
                f"Table ID: {table_id}\n"
                f"Reporting Scope: "
                f"{reporting_scope or 'Not established'}\n"
                f"Unit: {unit or 'Not established'}\n"
                f"Bounding Box: {bbox}\n"
                "Cell order is preserved within each row.\n"
            )

            current_rows = []

            for row_text in formatted_rows:

                candidate_rows = current_rows + [row_text]

                candidate_text = (
                    header + "\n".join(candidate_rows)
                )

                if (
                    len(candidate_text) > chunk_size
                    and current_rows
                ):

                    chunks.append({
                        "chunk_id": chunk_id,
                        "page": page_number,
                        "content_type": "table",
                        "table_id": table_id,
                        "reporting_scope": reporting_scope,
                        "unit": unit,
                        "bbox": bbox,
                        "text": (
                            header + "\n".join(current_rows)
                        )
                    })

                    chunk_id += 1
                    current_rows = [row_text]

                else:
                    current_rows.append(row_text)

            if current_rows:

                chunks.append({
                    "chunk_id": chunk_id,
                    "page": page_number,
                    "content_type": "table",
                    "table_id": table_id,
                    "reporting_scope": reporting_scope,
                    "unit": unit,
                    "bbox": bbox,
                    "text": header + "\n".join(current_rows)
                })

                chunk_id += 1

    return chunks
