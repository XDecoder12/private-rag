
from langchain_core.documents import Document

from ingestion.langchain.Ltext_splitter import (
    LangChainTextSplitter
)

from ingestion.langchain.Ltable_processor import (
    LangChainTableProcessor
)


class LangChainDocumentLoader:

    def __init__(
        self,
        chunk_size: int = 1000,
        chunk_overlap: int = 150
    ):

        self.text_splitter = LangChainTextSplitter(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap
        )

        self.table_processor = LangChainTableProcessor(
            chunk_size=chunk_size
        )

    def process_pages(
        self,
        pages: list[dict]
    ) -> list[Document]:

        documents = []

        for page_data in pages:

            page_number = page_data.get("page")
            text = page_data.get("text", "")

            # 1. Process ordinary text.
            text_documents = self.text_splitter.split_page(
                page_number=page_number,
                text=text
            )

            documents.extend(text_documents)

            # 2. Process structured tables.
            table_documents = self.table_processor.process_page(
                page_data
            )

            documents.extend(table_documents)

        # 3. Assign sequential chunk IDs.
        for chunk_id, document in enumerate(documents):

            document.metadata["chunk_id"] = chunk_id

        return documents

from langchain_core.documents import Document

from ingestion.langchain.Ltext_splitter import (
    LangChainTextSplitter
)

from ingestion.langchain.Ltable_processor import (
    LangChainTableProcessor
)
