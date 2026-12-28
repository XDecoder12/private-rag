"""Compare Ollama embedding models with dense search on identical report chunks."""

import argparse
import hashlib
import json
import time
from pathlib import Path

from qdrant_client import models

from retrieval.retriever import Retriever


MODELS = ("nomic", "qwen3", "bge-m3")
QUESTIONS = (
    "Which firms were appointed as joint statutory auditors of ONGC for FY 2022-23?",
    "Who inaugurated ONGC DARPAN, and on what date, according to the FY 2023-24 annual report?",
    "What were ONGC's absolute Scope 1 emissions in FY 2024-25, and in what unit were they reported?",
    "Compare ONGC's total dividend per share for FY 2022-23 and FY 2023-24, citing each year's own annual report.",
    "What does ONGC's FY 2024-25 annual report say about its target year for net-zero Scope 1 and Scope 2 emissions?",
    "In ONGC's FY 2023-24 annual report, what does EOR stand for in the section about screening onshore and offshore fields?",
    "What was ONGC's standalone statutory auditor remuneration for audit fees in FY 2022-23?",
    "Which ONGC deepwater project reported first oil in January 2024, according to its FY 2023-24 annual report?",
    "How much water did ONGC withdraw from groundwater sources in FY 2023-24, and what unit does the report use?",
    "What measures does ONGC describe in its FY 2024-25 annual report to manage cyber incidents and protect its systems?",
)


def fingerprint_collection(store):
    records = {}
    offset = None
    while True:
        points, offset = store.client.scroll(
            store.collection_name, limit=512, offset=offset,
            with_payload=["text", "filename", "page", "chunk_id"], with_vectors=False,
        )
        for point in points:
            payload = json.dumps(point.payload, sort_keys=True, ensure_ascii=False)
            records[point.id] = hashlib.sha256(payload.encode("utf-8")).digest()
        if offset is None:
            return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    retrievers = {model: Retriever(model=model) for model in MODELS}
    inventories = {}
    for model, retriever in retrievers.items():
        inventories[model] = fingerprint_collection(retriever.vector_store)
        print(f"{model}: verified {len(inventories[model]):,} chunk fingerprints", flush=True)

    source = inventories["qwen3"]
    common = [
        point_id for point_id, digest in source.items()
        if all(inventory.get(point_id) == digest for inventory in inventories.values())
    ]
    if not common:
        raise RuntimeError("The collections have no identical chunks.")
    identical = all(len(common) == len(inventory) for inventory in inventories.values())
    query_filter = None if identical else models.Filter(must=[models.HasIdCondition(has_id=common)])
    print(f"Comparing {len(common):,} identical chunks across all three models.", flush=True)

    report = {
        "collection_sizes": {model: len(items) for model, items in inventories.items()},
        "shared_chunks": len(common),
        "results": [],
    }
    counts = dict.fromkeys(MODELS, 0)
    pending = args.output.with_suffix(".tmp")
    for number, question in enumerate(QUESTIONS, start=1):
        rotation = (number - 1) % len(MODELS)
        for model in MODELS[rotation:] + MODELS[:rotation]:
            retriever = retrievers[model]
            store = retriever.vector_store
            started = time.perf_counter()
            vector = retriever.embedder.embed_query(question)
            points = store.client.query_points(
                store.collection_name, query=vector, query_filter=query_filter,
                search_params=models.SearchParams(exact=True), limit=10, with_payload=True,
            ).points
            report["results"].append({
                "number": number,
                "query": question,
                "model": model,
                "seconds": round(time.perf_counter() - started, 3),
                "hits": [
                    {"id": point.id, "score": point.score, **point.payload}
                    for point in points
                ],
            })
            pending.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            pending.replace(args.output)
            counts[model] += 1
            progress = "  |  ".join(f"{name:6} {counts[name]:2}/{len(QUESTIONS)}" for name in MODELS)
            print(f"{progress}  |  Finished Q{number:02d} - {model}", flush=True)


if __name__ == "__main__":
    main()
