# Research-paper chat adapter

The research adapter exposes the existing local research-paper dense and hybrid retrieval approach through the shared chat API. It reads PDFs only from an explicitly configured local directory and does not use, create or modify a Qdrant collection. Upload routing remains independent of this adapter.

## Configuration

Install the repository requirements and run a local Ollama service. Set the following environment variables before starting the backend:

- RESEARCH_PDF_DIR is required and points to a local directory containing approved PDF papers. Only regular PDF files immediately inside this directory are read. Symbolic links are skipped.
- RESEARCH_EMBEDDING_MODEL defaults to nomic-embed-text. Supported values are nomic-embed-text, qwen3-embedding:0.6b, and bge-m3. Their expected vector dimensions are 768, 1024 and 1024 respectively. A mismatch fails explicitly.
- OLLAMA_URL and LLM_MODEL use the existing application settings. LLM_MODEL defaults to qwen3:8b. Download and configure models locally before using the adapter.

Set RESEARCH_PDF_DIR to an approved directory containing only papers intended for this corpus. The backend must be able to read it. Changes to the directory are reflected on the next request.

## API requests

POST /chat/retrieve:

```json
{"corpus":"research","pipeline":"hardcoded","query":"What method did the study use?","mode":"hybrid","top_k":5}
```

mode accepts dense or hybrid. Dense ranks normalized vectors by cosine similarity. Hybrid uses the existing local BM25 algorithm and reciprocal rank fusion. Hybrid result score is its fusion score and dense_score gives cosine similarity. Each result includes filename, PDF page number, document ID, chunk ID and text.

POST /chat/ask:

```json
{"corpus":"research","pipeline":"hardcoded","question":"What method did the study use?","top_k":5}
```

Answers use hybrid retrieval and the configured local LLM. The model is instructed to answer only from supplied passages and cite filename and page. The sources array contains retrieved passages, which must be checked against the answer; it is not a guarantee that every source supports every claim. PDF extraction can misread tables, equations or multi-column layouts.

## Retrieval and operational details

PDF text is split independently by page into 250-word chunks with 50-word overlap. A SHA-256 of each file is used as document ID. All selected PDFs are parsed and embedded in memory for each request. This preserves the benchmark approach and avoids a shared or pre-existing vector index, but can be slow and memory-intensive for a large research collection. No document text, vectors, or generated reports are persisted by this adapter.

Local BM25 is not Qdrant native BM25. The adapter does not implement BGE-M3 sparse or multi-vector retrieval. Model-generated answers may be incorrect or may omit citations; verify against the paper. An empty or missing directory and unsupported model return an error rather than falling back to the ONGC corpus.

For Docker, the research folder and RESEARCH_PDF_DIR must be configured explicitly for the backend container. The existing Compose configuration does not mount or enable this corpus, and no production deployment or upload route is added by this integration.
