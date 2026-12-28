"""Run the same ten evidence-retrieval questions against all embedding models."""

import argparse
import contextlib
import io
import json
import time
from pathlib import Path

from retrieval.retriever import Retriever


QUESTIONS = (
    ("Governance lookup", "Who signed the independent auditor's report on ONGC's standalone financial statements for the year ended 31 March 2024?"),
    ("Narrative policy", "What does ONGC's FY 2024-25 annual report say about its target year for net-zero Scope 1 and Scope 2 emissions?"),
    ("Operational terminology", "In ONGC's FY 2023-24 annual report, what does EOR stand for in the section about screening onshore and offshore fields?"),
    ("Precise financial line item", "What was ONGC's standalone statutory auditor remuneration for audit fees in FY 2022-23?"),
    ("Two values in one report", "What dividend per share did ONGC recommend as its final dividend for FY 2023-24, and what was its total dividend per share for that year?"),
    ("Cross-report comparison", "Compare ONGC's crude oil price realization in US dollars per barrel in FY 2023-24 and FY 2024-25, citing evidence from both annual reports."),
    ("Entity and project status", "Which ONGC deepwater project reported first oil in January 2024, according to its FY 2023-24 annual report?"),
    ("Risk and mitigation", "What measures does ONGC describe in its FY 2024-25 annual report to manage cyber incidents and protect its systems?"),
    ("ESG table with units", "How much water did ONGC withdraw from groundwater sources in FY 2023-24, and what unit does the report use?"),
    ("Absent evidence", "What standalone statutory audit fee did ONGC report for FY 2035-36?"),
)

MODELS = ("nomic", "qwen3", "bge-m3")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--resume", action="store_true", help="Reuse results for unchanged questions.")
    args = parser.parse_args()
    retrievers = {model: Retriever(model=model) for model in MODELS}
    results = json.loads(args.output.read_text(encoding="utf-8")) if args.resume else []
    results = [row for row in results if row["query"] == QUESTIONS[row["number"] - 1][1]]
    completed = {(row["number"], row["model"]) for row in results}
    pending_output = args.output.with_suffix(".tmp")

    def show_progress(status):
        counts = [sum(model == key for _, key in completed) for model in MODELS]
        tally = "  |  ".join(
            f"{model:6} {count:2}/{len(QUESTIONS)}"
            for model, count in zip(MODELS, counts)
        )
        print(f"{tally}  |  {status}", flush=True)

    show_progress("Ready")
    for number, (category, query) in enumerate(QUESTIONS, start=1):
        rotation = (number - 1) % len(MODELS)
        for model in MODELS[rotation:] + MODELS[:rotation]:
            if (number, model) in completed:
                continue
            show_progress(f"Running Q{number:02d} - {model}")
            start = time.perf_counter()
            with contextlib.redirect_stdout(io.StringIO()):
                hits = retrievers[model].retrieve(query, top_k=5)
            elapsed = time.perf_counter() - start
            results.append({
                "number": number,
                "category": category,
                "query": query,
                "model": model,
                "seconds": round(elapsed, 3),
                "hits": [
                    {key: hit.get(key) for key in (
                        "filename", "page", "chunk_id", "content_type", "text",
                        "is_adjacent_context", "rerank_score",
                    )}
                    for hit in hits
                ],
            })
            pending_output.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
            pending_output.replace(args.output)
            completed.add((number, model))
            show_progress(f"Finished Q{number:02d} - {model} in {elapsed:.2f}s")


if __name__ == "__main__":
    main()
