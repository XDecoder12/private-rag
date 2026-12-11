
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_core.documents import Document


DEFAULT_CHUNK_SIZE = 1000
DEFAULT_CHUNK_OVERLAP = 150


class LangChainTextSplitter:

    def __init__(
        self,
        chunk_size: int = DEFAULT_CHUNK_SIZE,
        chunk_overlap: int = DEFAULT_CHUNK_OVERLAP
    ):

        if chunk_size <= 0:
            raise ValueError(
                "Chunk size must be greater than zero."
            )

        if chunk_overlap < 0 or chunk_overlap >= chunk_size:
            raise ValueError(
                "Invalid chunk overlap."
            )

        self.splitter = RecursiveCharacterTextSplitter(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            length_function=len,
            add_start_index=True,
            separators=[
                "\n\n",
                "\n",
                " ",
                ""
            ]
        )

    def split_page(
        self,
        page_number: int,
        text: str
    ) -> list[Document]:

        text = (text or "").strip()

        if not text:
            return []

        source_document = Document(
            page_content=text,
            metadata={
                "page": page_number,
                "content_type": "text",
                "reporting_scope": None,
                "unit": None
            }
        )

        documents = self.splitter.split_documents(
            [source_document]
        )

        return documents
