
from langchain_core.documents import Document


class LangChainTableProcessor:

    def __init__(self, chunk_size: int = 1000):

        if chunk_size <= 0:
            raise ValueError(
                "Chunk size must be greater than zero."
            )

        self.chunk_size = chunk_size

    def process_page(
        self,
        page_data: dict
    ) -> list[Document]:

        page_number = page_data.get("page")
        tables = page_data.get("tables", [])
        table_metadata = page_data.get("table_metadata", [])

        documents = []

        for table_index, table in enumerate(tables):

            if not table:
                continue

            metadata = (
                table_metadata[table_index]
                if table_index < len(table_metadata)
                else {}
            )

            reporting_scope = metadata.get("reporting_scope")
            unit = metadata.get("unit")
            bbox = metadata.get("bbox")

            # Format table rows while preserving cell order.
            formatted_rows = []

            for row_index, row in enumerate(table):

                cells = [
                    str(cell).strip() if cell is not None else ""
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
                f"Reporting Scope: {reporting_scope or 'Not established'}\n"
                f"Unit: {unit or 'Not established'}\n"
                f"Bounding Box: {bbox}\n"
                "Cell order is preserved within each row.\n"
            )

            current_rows = []

            def save_chunk(rows):

                if not rows:
                    return

                content = header + "\n".join(rows)

                if len(content) > self.chunk_size:

                    print(
                        f"[WARNING] Oversized table chunk: "
                        f"{table_id}, {len(content)} characters."
                    )

                documents.append(
                    Document(
                        page_content=content,
                        metadata={
                            "page": page_number,
                            "content_type": "table",
                            "table_id": table_id,
                            "reporting_scope": reporting_scope,
                            "unit": unit,
                            "bbox": bbox
                        }
                    )
                )

            for row_text in formatted_rows:

                candidate_rows = current_rows + [row_text]

                candidate_text = (
                    header + "\n".join(candidate_rows)
                )

                if (
                    len(candidate_text) > self.chunk_size
                    and current_rows
                ):

                    save_chunk(current_rows)

                    current_rows = [row_text]

                else:

                    current_rows.append(row_text)

            save_chunk(current_rows)

        return documents
