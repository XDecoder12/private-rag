# Research-paper chat adapter

The research adapter exposes the existing local research-paper dense and hybrid retrieval approach through the shared chat API. It reads approved managed PDFs or catalogued papers in a configured local directory. The workspace uses the shared document catalog for access checks. Research ranking runs in memory.

## Configuration

Install the repository requirements and run a local Ollama service. Set the following environment variables before starting the backend:

- RESEARCH_PDF_DIR is optional for managed PDF uploads. For standalone use it points to a local directory containing approved PDF papers. Only regular PDF files immediately inside this directory are read. Symbolic links are skipped.
- RESEARCH_EMBEDDING_MODEL defaults to nomic-embed-text. Supported values are nomic-embed-text, qwen3-embedding:0.6b, and bge-m3. Their expected vector dimensions are 768, 1024 and 1024 respectively. A mismatch fails explicitly.
- OLLAMA_URL and LLM_MODEL use the existing application settings. LLM_MODEL defaults to qwen3:8b. Download and configure models locally before using the adapter.

For the workspace, upload PDFs to Research papers. Directory files are only searchable through chat when their SHA-256 IDs are also in the accessible research catalog. Placing a file in the directory alone does not grant access.

## API requests

Sign in first. The following examples explicitly choose a pipeline and require an administrator. Other roles omit the pipeline field. Both endpoints accept an optional document_ids array from GET /documents.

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

PDF text is split independently by page into 250-word chunks with 50-word overlap. Managed PDFs keep the upload ID. Directory papers use the file SHA-256. All selected PDFs are parsed and embedded in memory for each request. This preserves the benchmark approach and avoids a shared or pre-existing vector index, but can be slow and memory-intensive for a large research collection. No document text, vectors, or generated reports are persisted by this adapter.

Local BM25 is not Qdrant native BM25. The adapter does not implement BGE-M3 sparse or multi-vector retrieval. Model-generated answers may be incorrect or may omit citations; verify against the paper. A scoped search without matching text returns no passages. There is no fallback to the ONGC corpus.

For Docker, make managed uploads readable in the backend container. Directory mode additionally requires an explicit folder mount and RESEARCH_PDF_DIR.
