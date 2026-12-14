from time import perf_counter

import numpy as np
import requests


def ranked_pages(scores, pairs):
    # A stable sort resolves exact ties in canonical chunk order.
    return list(dict.fromkeys(pairs[index] for index in np.argsort(-scores, kind="stable")))


def page_metrics(pages, relevant):
    ranks = [i for i, page in enumerate(pages, 1) if page in relevant]
    first = ranks[0] if ranks else None
    matches = sum(rank <= 5 for rank in ranks)
    return {"first_relevant_rank": first,
            **{f"hit{n}": int(first is not None and first <= n) for n in (1, 3, 5, 10)},
            "mrr5": 1 / first if matches else 0.0,
            "mrr10": 1 / first if first is not None and first <= 10 else 0.0,
            "recall5": matches / len(relevant), "precision5": matches / 5}


def evaluate(embed_query, matrix, corpus, questions, top_k, passes):
    pairs = [(chunk["filename"], chunk["page"]) for chunk in corpus["chunks"]]
    indexed = set(pairs)
    outcomes = [{} for _ in questions]
    for pass_number in range(passes):
        print(f"Query pass {pass_number + 1}/{passes}", flush=True)
        for q, outcome in zip(questions, outcomes):
            samples = outcome.setdefault("samples", [])
            errors = outcome.setdefault("errors", [])
            try:
                start = perf_counter()
                vector = embed_query(q["question"])
                embedding_end = perf_counter()
                pages = ranked_pages(matrix @ vector, pairs)
                end = perf_counter()
            except (ValueError, RuntimeError, KeyError, requests.RequestException) as exc:
                errors.append(f"pass {pass_number + 1}: {type(exc).__name__}")
                continue
            if "pages" in outcome and outcome["pages"] != pages:
                outcome["ranking_changed"] = True
            outcome.setdefault("pages", pages)
            samples.append([(embedding_end - start) * 1000,
                            (end - embedding_end) * 1000, (end - start) * 1000])
    rows = []
    for q, outcome in zip(questions, outcomes):
        pages = outcome.get("pages", [])
        relevant = {(q["document"], page) for page in q["relevant_pages"]}
        metrics = page_metrics(pages, relevant) if pages else {}
        observation = ""
        if not pages:
            observation = "No successful retrieval"
        elif not metrics["hit5"]:
            observation = ("Correct document, other pages in top five"
                           if any(doc == q["document"] for doc, _ in pages[:5])
                           else "Expected document absent from top five")
            if metrics["first_relevant_rank"]:
                observation += f". First relevant page at rank {metrics['first_relevant_rank']}"
            missing = relevant - indexed
            if missing:
                observation += ". Expected pages absent from the canonical chunks"
            if "table" in q["category"].casefold():
                observation += ". Review table extraction and chunk boundaries"
        timings = outcome["samples"]
        medians = np.median(timings, axis=0).tolist() if timings else [None] * 3
        rows.append({key: q[key] for key in ("test_id", "document", "category", "difficulty")}
                    | {"expected_pages": q["relevant_pages"],
                       "retrieved_pages": pages[:top_k] if pages else None}
                    | metrics | dict(zip(("query_embedding_ms", "ranking_ms", "total_ms"), medians))
                    | {"error": "; ".join(outcome["errors"]),
                       "ranking_changed": outcome.get("ranking_changed", False),
                       "observation": observation, "timing_samples_ms": timings})
    return rows


def self_test():
    pages = ranked_pages(np.array([4, 3, 2, 2]), [("a", 1), ("a", 1), ("a", 2), ("b", 2)])
    assert pages == [("a", 1), ("a", 2), ("b", 2)]
    metrics = page_metrics(pages, {("b", 2), ("b", 3)})
    assert metrics["hit1"] == 0 and metrics["hit3"] == metrics["hit5"] == 1
    assert metrics["mrr5"] == 1 / 3 and metrics["recall5"] == 0.5
    assert metrics["precision5"] == 0.2
    assert page_metrics(pages, {("b", 1)})["hit5"] == 0


def synthetic_corpus():
    samples = [
        ("synthetic-a.pdf", 1, "The observatory uses mirrors to gather starlight."),
        ("synthetic-a.pdf", 1, "Telescope mirrors focus light from distant stars."),
        ("synthetic-a.pdf", 2, "Cloud cover makes optical astronomy difficult."),
        ("synthetic-b.pdf", 1, "A sourdough starter ferments flour and water."),
        ("synthetic-b.pdf", 2, "Salt raises the boiling point of water."),
    ]
    chunks = [{"filename": filename, "page": page, "text": text}
              for filename, page, text in samples]
    questions = [
        {"test_id": "SYN1", "document": "synthetic-a.pdf", "relevant_pages": [1],
         "question": "How do telescopes collect light?", "category": "Direct factual", "difficulty": "Easy"},
        {"test_id": "SYN2", "document": "synthetic-b.pdf", "relevant_pages": [2],
         "question": "What raises the boiling point of water?", "category": "Direct factual", "difficulty": "Easy"},
    ]
    return {"chunks": chunks, "extraction": {
        name: {"physical_pages": 2} for name in ("synthetic-a.pdf", "synthetic-b.pdf")
    }}, questions
