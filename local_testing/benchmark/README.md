# ONGC policy retrieval benchmark

The full run requires these two PDFs under `data/uploads/` and a locally reviewed `ground_truth.json` beside this guide:

- `MMManual070922.pdf`
- `ONGC Discipline and appeal rules.pdf`

The document check reads the physical page count and fingerprints the PDF bytes. Source text stays on this machine. The only inference endpoint the benchmark contacts is Ollama at loopback address `127.0.0.1:11434`. The benchmark ignores generated caches, logs and results.

## Ground truth

Prepare an array of at least 30 independently checked questions per document. Use the PDF body and one-based physical pages. Check the CDA rule references and page offsets against the actual rule text. Include varied sections, categories, and difficulty levels. Include every verified page that independently supports the answer or is necessary for a multi-page answer. Review the dataset before running any model and keep unanswerable items outside the primary dataset.

Each record has the following format. The placeholders are illustrative.

```json
{
  "test_id": "MM001",
  "document": "MMManual070922.pdf",
  "question": "<question>",
  "expected_answer": "<verified answer>",
  "relevant_pages": [16],
  "section_reference": "<section in the document body>",
  "category": "Authority and responsibility",
  "difficulty": "Easy"
}
```

## Run from the repository root in PowerShell

```powershell
$env:MPLCONFIGDIR = Join-Path $PWD 'local_testing/benchmark/cache/matplotlib'
$env:PYTHONUNBUFFERED = '1'
& .venv/Scripts/python.exe local_testing/benchmark/prepare_dataset.py
& .venv/Scripts/python.exe local_testing/benchmark/prepare_dataset.py --freeze-reviewed
& .venv/Scripts/python.exe local_testing/benchmark/embedding_benchmark.py 2>&1 |
    Tee-Object -FilePath local_testing/benchmark/execution_log.txt
```

The freeze flag attests to manual review. The script validates the schema, coverage and physical page bounds, then hashes the labels and documents. It cannot verify answer correctness. Results and execution logs may contain benchmark metadata and should remain local.

Append `--smoke` to run the synthetic test with the same installed models. Its outputs go to `smoke_results/`. The report needs XlsxWriter and Matplotlib in the virtual environment. The numerical benchmark also uses NumPy and the installed production ingestion dependencies.

The production chunker uses 1,000 characters with 150 overlap in ingestion. The comparable embedding batch size is 32. The production extractor uses financial keywords to select candidate table pages. Its table coverage on policy manuals can therefore be incomplete. The benchmark records pages with no extracted content and physical pages where table extraction reported a warning. OCR is outside this benchmark.

An identical run can resume from complete model and batch checkpoints. Cached batch times are the original durations. Change the cache namespace before measuring a fresh timing run. Use the full model list to refresh consolidated reports after selectively re-running a model. Exact retrieval uses the combined corpus and deduplicates by document and page. Query latency pools all measured passes and ranking accuracy uses the first successful ranking. A model with a query failure is omitted from aggregate comparisons and the affected question is recorded.

## Production retrieval ablation

After the primary comparison has finished for all three models, run:

```powershell
& .venv/Scripts/python.exe local_testing/benchmark/hybrid_ablation.py
```

The wrapper uses the production Nomic embedder without prefixes, the production
dense and BM25 search methods, query expansion, RRF, reranking and adjacent
context. It creates or reuses a separately named benchmark collection with a
scored text index and phrase matching. Each strategy is scored against the same
five-unique-page budget. Adjacent chunks contribute to latency only.
