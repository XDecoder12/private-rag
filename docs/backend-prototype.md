# Shared document prototype backend

The prototype serves a shared document collection to users on an approved organisational network. Per-document permissions and user sign-in are outside the current prototype scope. The current Docker configuration binds both the backend and Qdrant host ports to 127.0.0.1. It is for local testing. A network-accessible deployment requires the organisation's approved firewall rules, internal hostname and TLS certificate, plus an agreed reverse-proxy configuration. Do not expose Qdrant or Ollama directly to employees.

## Configuration

Environment variables are read by app/config.py. Existing process variables take precedence over .env.

| Variable | Default | Purpose |
|---|---|---|
| QDRANT_URL | http://localhost:6333 | Qdrant endpoint for a backend running directly on the host. Docker Compose sets it to http://qdrant:6333. |
| OLLAMA_URL | http://localhost:11434 | Ollama endpoint for host execution. Compose defaults to http://host.docker.internal:11434. |
| EMBEDDING_MODEL | nomic-embed-text | Local embedding model. |
| LLM_MODEL | qwen3:8b | Local answer-generation model. |
| DOCUMENT_DB_PATH | data/metadata/documents.sqlite3 under the project root | SQLite document metadata path. |

The current collection and embedder require 768-dimensional vectors. Do not change the embedding model to a model with different dimensions against the existing collection. A change requires a separately planned compatible collection and re-embedding.

Compose's host.docker.internal address must reach a locally managed Ollama instance from inside the backend container. On Windows, this depends on Docker Desktop and the Ollama listener. The usual loopback-only host listener may not be reachable from a container. Resolve this with the host administrator under the approved network policy; do not open an unauthenticated Ollama service to the organisational network or the internet.

## API contract

Interactive OpenAPI documentation is available at /docs on the local backend.

- POST /documents/upload accepts multipart field file. Supported formats are PDF, DOCX and UTF-8 TXT, with a 50 MB maximum. On success the response contains document_id, filename, pages_extracted and chunks_stored. DOCX and TXT have no reliable PDF page number.
- GET /documents returns document_id, filename and chunk_count. Documents uploaded after the metadata change also include status and pages. Previously indexed Qdrant documents remain visible.
- DELETE /documents/{document_id} removes indexed points and, for documents managed by the metadata database, the corresponding uploaded file and metadata. A document marked processing cannot be deleted. A deletion interrupted after it starts can be retried.
- POST /chat/retrieve accepts query, top_k from 1 to 20, and mode dense or hybrid. The default is hybrid.
- POST /chat/ask accepts question and top_k from 1 to 20 and calls the existing answer pipeline.
- GET /health reads the Qdrant point count. It reports healthy when the collection is reachable and degraded otherwise. The status response describes Qdrant only, not model readiness.

Uploads use DocumentIngestor. Its default standalone ingestion retains its existing stable ID behavior; API uploads pass their existing short random ID and original filename explicitly. Metadata is recorded as processing before ingestion, then ready after indexing. If a failed upload cannot be cleaned up, its metadata is marked cleanup_required and the response includes its document ID. Deletion can be retried. If the process crashes during processing, the metadata can remain processing and needs operator investigation before cleanup; do not assume it is safe to delete while another worker may still be ingesting it.

The list route still reads Qdrant to include pre-existing documents. SQLite currently stores metadata only for uploads made after this integration. Existing indexed documents are not backfilled and may not have a managed file path.

## Local Docker test

### ONGC chat pipeline selection

Both chat endpoints accept optional `corpus` and `pipeline` fields. The registered
corpus is `ongc`. Its default `hardcoded` adapter serves existing requests.
Select `"pipeline": "langchain_v2"` for Qwen3 v2 or
`"pipeline": "langchain_bge_m3"` for BGE-M3 retrieval and answers.
`/chat/retrieve` accepts `dense` and `hybrid` for both. BGE-M3 stores its
1,024-dimensional embeddings in `ongc_knowledge_base_v2_bge_m3` and uses a
BM25 text index in hybrid mode. Index the reports for BGE-M3 with
`python -m ingestion.langchain.Lingestor --model bge-m3 <pdf-path> ...`.
The ingestion command accepts report PDFs inside this checkout?s `data/uploads`.
The Qwen3 path continues to use `ongc_knowledge_base_v2`.

`ONGC_DEFAULT_PIPELINE` controls the default for requests that omit the pipeline.
`RAG_DISABLED_PIPELINES` accepts a comma-separated list such as
`ongc:langchain_v2`. A disabled selection returns HTTP 503. Set the default to an
enabled pipeline before disabling the previous default.

LangChain chat opens the existing `ongc_knowledge_base_v2` collection without
creating or migrating it. It needs 1,024-dimensional Qwen3 embeddings and a
BM25-scored text index for hybrid retrieval and answers. Upload, list, delete,
and health retain their existing hardcoded-backend behavior.

Research and manuals contributors each have a separate registration file under
`app/corpus_adapters/`. In `research.py`, add a `ChatPipeline` for the
`research` key. In `manuals.py`, use `hr` and/or `mm`. These registrations
automatically expose a hardcoded-only chat pipeline for the matching corpus.
The callables accept `query, top_k, mode` for retrieval and
`question, top_k` for answers. Wiring uploads into those corpora and
authorizing restricted documents are separate changes.

### Running the backend

Build the backend with docker compose build backend. The Docker build context excludes uploads, metadata, Qdrant data and .env. No runtime service needs to be started to build.

When the host is ready for testing, docker compose up starts the existing Qdrant service and the new backend. Both published ports are bound to localhost. The API listens at http://127.0.0.1:8000 and Qdrant at http://127.0.0.1:6333. Data is persisted in data/uploads, data/metadata and data/qdrant_storage. Back up all three consistently before migration or recovery.

The existing live text index inspected during integration lacks BM25 scoring. Hybrid retrieval on that collection will report the incompatibility until a non-destructive migration to a separately verified BM25-enabled collection is completed. Do not replace indexes or delete the existing collection. Dense retrieval is still available.

Before shared deployment, validate the full upload, retrieval and answer workflow on the chosen Windows host with its local models and synthetic documents. Verify browser access using the frontend when available, restrict the application entry point to the approved network, configure internal HTTPS and test that Qdrant and Ollama are not directly reachable by users. The frontend, host network rules and certificates require the team and network administrator.

### HR and MM manuals

Place the approved PDFs in this checkout's `data/uploads` directory and run
these commands with the backend's Python environment, local Ollama (Nomic), and
the same Qdrant settings used by the backend.

- HR uses `ONGC Discipline and appeal rules.pdf`. Index it with
  `python -m app.corpus_adapters.manuals hr`.
- MM uses `MMManual070922.pdf`. Index it with
  `python -m app.corpus_adapters.manuals mm`.

Each command builds a separate Qdrant index and publishes its chat alias after
ingestion completes. A subsequent command skips an already published index.
Use `"corpus": "hr"` or `"corpus": "mm"` in `POST /chat/retrieve` (dense or
hybrid) or `POST /chat/ask` (hybrid). Both accept `"pipeline": "hardcoded"`
or use it by default. The manuals can be disabled with
`RAG_DISABLED_PIPELINES=hr:hardcoded,mm:hardcoded`.

## Choose sources for a question

Sign in, open a chat and choose a collection in the question toolbar. Expand **Sources** above the question. Check individual documents or use **Select all** for the entire active collection. The filename filter only changes which rows are visible. Refresh after uploads or access changes. Selections are separate per chat and collection and clear on reload. A new chat starts with all accessible sources selected. Clearing every checkbox disables sending.

Both chat requests take the same optional `document_ids` array. Use IDs from authenticated `GET /documents` with the matching corpus, allowed access and ready status (legacy indexed documents may have no status). The UI sends a snapshot of the IDs with each question. For example, replace the sample IDs below with IDs from your own catalog.

`POST /chat/retrieve`
```json
{"corpus":"annual","document_ids":["report-a","report-b"],"query":"Compare revenue","mode":"hybrid"}
```

`POST /chat/ask`
```json
{"corpus":"annual","document_ids":["report-a","report-b"],"question":"Compare revenue","compact":false}
```

Omitting the field or sending null uses all accessible documents in the collection. An empty array yields no evidence and skips generation. A stale, inaccessible or cross-collection ID rejects the entire request with HTTP 403. Refresh and review the selection. The server checks access again for the answer. Only returned passages from selected documents enter model context. Ranking may return fewer documents than selected. Brief answers use just the best passage.

The research adapter reads PDFs. Use the shared retriever for indexed TXT or DOCX uploads. Separate LangChain indexes must contain matching document IDs. Missing IDs yield no matches and never trigger a broader search.
