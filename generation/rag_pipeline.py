
from retrieval.retriever import Retriever
from generation.llm import LLMService
from generation.prompts import SYSTEM_PROMPT


class RAGPipeline:

    def __init__(self):
        self.retriever = Retriever()
        self.llm = LLMService()

    def ask(self, question: str, top_k: int = 5) -> dict:

        # Validate the question
        if not question or not question.strip():
            raise ValueError("Question cannot be empty.")

        # Step 1: Retrieve relevant document chunks
        retrieved_chunks = self.retriever.retrieve(
            query=question,
            top_k=top_k
        )

        # Step 2: Handle cases where no chunks are retrieved
        if not retrieved_chunks:
            return {
                "answer": (
                    "I could not find relevant information "
                    "in the available documents."
                ),
                "sources": []
            }

        # Step 3: Prepare context for the LLM
        context_parts = []

        for chunk in retrieved_chunks:

            source = (
                f"Source: {chunk['filename']}\n"
                f"Page: {chunk['page']}\n"
                f"Content: {chunk['text']}"
            )

            context_parts.append(source)

        context = "\n\n".join(context_parts)

        # Step 4: Generate the answer using the LLM
        answer = self.llm.generate(
            question=question,
            context=context,
            system_prompt=SYSTEM_PROMPT
        )

        # Step 5: Prepare source information
        sources = []
        seen_sources = set()

        for chunk in retrieved_chunks:

            source_key = (
                chunk["document_id"],
                chunk["page"],
                chunk["chunk_id"]
            )

            if source_key in seen_sources:
                continue

            seen_sources.add(source_key)

            sources.append({
                "document_id": chunk["document_id"],
                "filename": chunk["filename"],
                "page": chunk["page"],
                "chunk_id": chunk["chunk_id"],
                "excerpt": chunk["text"]
            })

        # Step 6: Return answer and sources
        return {
            "answer": answer,
            "sources": sources
        }


# Test the RAG pipeline independently
if __name__ == "__main__":

    pipeline = RAGPipeline()

    question = "How can equipment failures be prevented?"

    result = pipeline.ask(question)

    print("\nANSWER:")
    print(result["answer"])

    print("\nSOURCES:")

    for source in result["sources"]:
        print(
            f"{source['filename']} - "
            f"Page {source['page']}"
        )
