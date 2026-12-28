#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
umask 077
export NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost
export GGML_METAL_DEVICES=0 LLAMA_ARG_DEVICE=none LLAMA_ARG_NO_HOST=1
export OLLAMA_HOST=127.0.0.1:11434 OLLAMA_NO_CLOUD=1 OLLAMA_MAX_LOADED_MODELS=1
export OLLAMA_URL=http://127.0.0.1:11434 QDRANT_URL=http://127.0.0.1:16333
export DOCUMENT_DB_PATH="$PWD/data/mac-local/metadata/documents.sqlite3" UPLOAD_DIR="$PWD/data/mac-local/uploads"
export LLM_MODEL="${LLM_MODEL:-qwen3:0.6b}" EMBEDDING_MODEL=nomic-embed-text
export PATH="/opt/homebrew/bin:$PATH"
export LANGSMITH_TRACING=false LANGCHAIN_TRACING_V2=false
here="$PWD"
qpid=""
opid=""
cleanup() {
  if [[ -n "$qpid" ]]; then kill "$qpid" 2>/dev/null || true; fi
  if [[ -n "$opid" ]]; then kill "$opid" 2>/dev/null || true; fi
}
trap cleanup EXIT
probe() { curl -fs --max-time 2 "$1" >/dev/null; }
if probe "$QDRANT_URL/"; then echo "Port 16333 is already in use. Check the running Mac workspace."; exit 1; fi
if ! probe "$OLLAMA_URL/api/version"; then
  ollama serve >/dev/null 2>&1 &
  opid=$!
fi
cd data/mac-local
QDRANT__SERVICE__HOST=127.0.0.1 QDRANT__SERVICE__HTTP_PORT=16333 QDRANT__SERVICE__GRPC_PORT=16334 QDRANT__TELEMETRY_DISABLED=true ./bin/qdrant --disable-telemetry >/dev/null &
qpid=$!
cd "$here"
for i in {1..40}; do
  kill -0 "$qpid"
  if probe "$QDRANT_URL/readyz" && probe "$OLLAMA_URL/api/version"; then break; fi
  sleep 1
done
probe "$QDRANT_URL/readyz" && probe "$OLLAMA_URL/api/version" || { echo "Check Qdrant and Ollama."; exit 1; }
for model in "$LLM_MODEL" "$EMBEDDING_MODEL"; do
  ollama show "$model" >/dev/null || { echo "Missing model: $model"; exit 1; }
done
.venv/bin/python -c 'from retrieval.vector_store import VectorStore; VectorStore().client.close()'
echo "Open http://127.0.0.1:8000/ui/ in your browser. Press Control-C to stop."
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
