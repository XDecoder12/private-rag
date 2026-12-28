"""Evaluate production retrieval stages using a separate local benchmark collection."""
import io
import json
from collections import defaultdict
from contextlib import redirect_stdout
from statistics import mean, median
from time import perf_counter

from embedding_benchmark import CONFIG, NOMIC, Ollama, embed_corpus
from prepare_dataset import HERE, MANIFEST, canonical_chunks, fingerprint, inspect_documents, read_labels, save_json
from retrieval_benchmark import page_metrics
from retrieval import vector_store
from retrieval.retriever import Retriever
from qdrant_client import models

STRATEGIES = ("Dense", "BM25", "Dense + BM25 + RRF", "Hybrid + reranking",
              "Hybrid + reranking + adjacent context")


def evaluate(retriever, questions):
    results = defaultdict(list)
    store = retriever.vector_store
    for index, row in enumerate(questions, 1):
        query = row["question"]
        relevant = {(row["document"], p) for p in row["relevant_pages"]}
        start = perf_counter()
        vector = retriever.embedder.embed_query(query)
        dense = store.search(vector, top_k=100)
        dense_seconds = perf_counter() - start
        start = perf_counter()
        sparse = store.search_bm25(query, top_k=100)
        sparse_seconds = perf_counter() - start
        start = perf_counter()
        rankings = [("dense", dense), ("bm25", sparse)]
        is_financial = bool(retriever._get_metric_aliases(query))
        if is_financial:
            rankings = [("dense", retriever._merge_ranked_results(
                dense, store.search(vector, top_k=100, content_type="table"))),
                ("bm25", retriever._merge_ranked_results(
                    sparse, store.search_bm25(query, top_k=100, content_type="table")))]
        for expanded in retriever._expand_query(query):
            vector = retriever.embedder.embed_query(expanded)
            dense_expanded = store.search(vector, top_k=100)
            sparse_expanded = store.search_bm25(expanded, top_k=100)
            if is_financial:
                dense_expanded = retriever._merge_ranked_results(
                    dense_expanded, store.search(vector, top_k=100, content_type="table"))
                sparse_expanded = retriever._merge_ranked_results(
                    sparse_expanded, store.search_bm25(expanded, top_k=100, content_type="table"))
            rankings.extend((("dense", dense_expanded), ("bm25", sparse_expanded)))
        fused = retriever._fuse_results(rankings)
        fusion_seconds = dense_seconds + sparse_seconds + perf_counter() - start
        start = perf_counter()
        ranked = retriever._rerank(query, [dict(result) for result in fused])
        rerank_seconds = fusion_seconds + perf_counter() - start
        start = perf_counter()
        # Use one anchor per page to give all strategies the same five-page budget.
        seeds_by_page = {}
        for result in ranked:
            seeds_by_page.setdefault((result["filename"], result["page"]), result)
        seeds = list(seeds_by_page.values())[:5]
        with redirect_stdout(io.StringIO()):
            expanded = retriever._expand_with_adjacent_context(seeds)
        adjacent_seconds = rerank_seconds + perf_counter() - start
        anchors = [r for r in expanded if not r["is_adjacent_context"]]
        for strategy, hits, seconds in zip(STRATEGIES, (dense, sparse, fused, ranked, anchors),
                                            (dense_seconds, sparse_seconds, fusion_seconds,
                                             rerank_seconds, adjacent_seconds)):
            pages = list(dict.fromkeys((r["filename"], r["page"]) for r in hits))[:5]
            metrics = page_metrics(pages, relevant)
            results[strategy].append((metrics["hit5"], metrics["mrr5"], metrics["recall5"],
                                      seconds * 1000))
        if index % 10 == 0:
            print(f"Hybrid ablation: {index}/{len(questions)} questions", flush=True)
    return [{"Retrieval Strategy": name, "Hit@5": mean(hit), "MRR@5": mean(mrr),
             "Recall@5": mean(recall), "Median Latency": median(latency), "Status": "Measured"}
            for name, values in results.items() for hit, mrr, recall, latency in [zip(*values)]]


def main():
    output = HERE / "results"
    primary = json.loads((output / "run_metadata.json").read_text())
    import csv

    with (output / "model_comparison.csv").open(encoding="utf-8-sig", newline="") as file:
        model_count = len(list(csv.DictReader(file)))
    if primary["errors"] or model_count != 3:
        raise ValueError("Complete primary results required")
    config = json.loads(CONFIG.read_text())
    documents = inspect_documents()
    questions, labels = read_labels(documents)
    if labels != primary["run"]["labels"] or labels != json.loads(MANIFEST.read_text()):
        raise ValueError("Ground truth does not match the completed primary run")
    corpus = canonical_chunks(documents, config, HERE / "cache")
    api = Ollama(config["timeout_seconds"])
    installed = {r["name"]: r["digest"] for r in api.call("tags")["models"]}
    model = dict(next(m for m in config["models"] if m["id"] == NOMIC), document_prefix="", query_prefix="")
    key = fingerprint({"corpus": fingerprint(corpus), "model": installed[NOMIC],
                       "policy": "production-unprefixed-scored-text-v1", "batch": config["batch_size"]})
    # Only the benchmark process sees this collection name override.
    vector_store.COLLECTION_NAME = f"ongc_benchmark_{key[:16]}"
    try:
        api.embed(model, ["Generic warm-up sentence."])
        retriever = Retriever()
        store = retriever.vector_store
        store.client.create_payload_index(
            collection_name=vector_store.COLLECTION_NAME, field_name="text",
            field_schema=models.TextIndexParams(type=models.TextIndexType.TEXT,
                                                tokenizer=models.TokenizerType.WORD,
                                                phrase_matching=True, scoring=True), wait=True)
        if store.client.count(vector_store.COLLECTION_NAME, exact=True).count != len(corpus["chunks"]):
            matrix, _, _ = embed_corpus(api, model, corpus["chunks"], config, HERE / "cache" / key)
            for filename in documents:
                offsets = [i for i, c in enumerate(corpus["chunks"]) if c["filename"] == filename]
                chunks = [corpus["chunks"][i] for i in offsets]
                store.add_chunks(chunks, matrix[offsets].tolist(), chunks[0]["document_id"], filename)
        if store.client.count(vector_store.COLLECTION_NAME, exact=True).count != len(corpus["chunks"]):
            raise RuntimeError("Benchmark collection count mismatch")
        results = evaluate(retriever, questions)
        save_json(output / "hybrid_metrics.json", {
            "collection": vector_store.COLLECTION_NAME, "rows": results,
            "labels": labels, "corpus": primary["run"]["corpus"],
            "methodology": "Production Nomic without prefixes. One pass, 100 candidates per channel, "
                           "five unique ranked pages. Hybrid includes production expansion and conditional "
                           "table searches. Neighbours add latency and do not alter ranked page metrics."
        })
        from reporting import write_reports

        checkpoints = HERE / "cache" / fingerprint(primary["run"])
        primary_results = {m["id"]: json.loads((checkpoints /
                            (m["id"].replace(":", "-") + ".json")).read_text())
                           for m in config["models"]}
        write_reports(output, primary_results, primary, NOMIC)
    finally:
        api.call("embed", {"model": NOMIC, "input": [], "keep_alive": 0})


if __name__ == "__main__":
    main()
