import argparse
import json
import os
import platform
import shutil
import sys
from datetime import datetime
from time import perf_counter
from pathlib import Path

import numpy as np
import requests

from prepare_dataset import (HERE, ROOT, MANIFEST, canonical_chunks, digest,
                             fingerprint, inspect_documents, read_labels, save_json)
from retrieval_benchmark import evaluate, self_test, synthetic_corpus


CONFIG = HERE / "benchmark_config.json"
NOMIC = "nomic-embed-text:latest"


class Ollama:
    def __init__(self, timeout):
        self.session = requests.Session()
        self.session.trust_env = False
        self.timeout = timeout

    def call(self, path, body=None):
        response = self.session.request(
            "GET" if body is None else "POST", "http://127.0.0.1:11434/api/" + path,
            json=body, timeout=(5, self.timeout), allow_redirects=False,
        )
        if response.status_code != 200:
            raise RuntimeError(f"Ollama /api/{path} returned HTTP {response.status_code}")
        return response.json()

    def embed(self, model, texts):
        data = self.call("embed", {"model": model["id"], "input": texts,
                                   "truncate": False, "keep_alive": "30m"})
        vectors = normalize(data["embeddings"], len(texts), model["dimensions"])
        return vectors, data.get("load_duration", 0) / 1e9


def normalize(data, count, dimensions):
    vectors = np.asarray(data, dtype=np.float32)
    if vectors.shape != (count, dimensions) or not np.isfinite(vectors).all():
        raise ValueError("Unexpected embedding shape or nonfinite values")
    lengths = np.linalg.norm(vectors, axis=1)
    if not np.isfinite(lengths).all() or np.any(lengths <= 0):
        raise ValueError("Invalid embedding norm")
    return vectors / lengths[:, None]


def embed_corpus(api, model, chunks, config, cache):
    batch_size = config["batch_size"]
    batches = []
    times = []
    cached_count = 0
    for offset in range(0, len(chunks), batch_size):
        batch = chunks[offset:offset + batch_size]
        checkpoint = cache / f"batch-{offset:07d}.npz"
        if checkpoint.exists():
            with np.load(checkpoint) as saved:
                vectors = normalize(saved["vectors"], len(batch), model["dimensions"])
                seconds = float(saved["seconds"])
            if not np.isfinite(seconds) or seconds <= 0:
                raise ValueError("Invalid saved embedding duration")
            cached_count += 1
        else:
            texts = [model["document_prefix"] + chunk["text"] for chunk in batch]
            start = perf_counter()
            vectors, _ = api.embed(model, texts)
            seconds = perf_counter() - start
            cache.mkdir(parents=True, exist_ok=True)
            temporary = checkpoint.with_suffix(".tmp")
            with temporary.open("wb") as file:
                np.savez(file, vectors=vectors, seconds=seconds)
            temporary.replace(checkpoint)
        batches.append(vectors)
        times.append(seconds)
        print(f"{model['id']} embedded {offset + len(batch)}/{len(chunks)}", flush=True)
    return np.concatenate(batches), sum(times), cached_count


def run_model(api, model, corpus, questions, config, cache):
    _, load_seconds = api.embed(model, [model["document_prefix"] + "Generic warm-up sentence."])
    matrix, seconds, cached_batches = embed_corpus(api, model, corpus["chunks"], config, cache)
    running = api.call("ps").get("models", [])
    hardware = next((row for row in running if row["name"] == model["id"]), {})
    api.embed(model, [model["query_prefix"] + "Where is the nearest station?"])
    rows = evaluate(lambda query: api.embed(model, [model["query_prefix"] + query])[0][0],
                    matrix, corpus, questions, config["top_k"], config["query_passes"])
    return {"model": model, "embedding_seconds": seconds, "cached_batches": cached_batches,
            "load_seconds": load_seconds, "runtime": hardware, "questions": rows,
            "completed_at": datetime.now().astimezone().isoformat()}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--models", nargs="+", help="Exact IDs from benchmark_config.json")
    args = parser.parse_args()
    config = json.loads(CONFIG.read_text())
    for key in ("batch_size", "query_passes", "timeout_seconds"):
        if type(config[key]) is not int or config[key] < 1:
            raise ValueError(f"{key} must be a positive integer")
    if type(config["top_k"]) is not int or config["top_k"] < 5:
        raise ValueError("top_k must be at least five to preserve the primary metric")
    models = config["models"]
    if args.models:
        if set(args.models) - {model["id"] for model in models}:
            raise ValueError("Unknown model selection")
        models = [model for model in models if model["id"] in args.models]
    cache = HERE / "cache"
    if args.smoke:
        self_test()
        corpus, questions = synthetic_corpus()
        labels = {"ground_truth_sha256": fingerprint(questions), "synthetic": True}
        cache = cache / "smoke"
    else:
        documents = inspect_documents()
        questions, labels = read_labels(documents)
        if not MANIFEST.exists() or json.loads(MANIFEST.read_text()) != labels:
            raise ValueError("Review and freeze labels with prepare_dataset.py --freeze-reviewed")
        corpus = canonical_chunks(documents, config, cache)
    from reporting import write_reports

    api = Ollama(config["timeout_seconds"])
    installed = {row["name"]: row for row in api.call("tags")["models"]}
    runtime = {
        "OS": platform.platform(), "Python": platform.python_version(), "NumPy": np.__version__,
        "CPU": platform.processor(), "Logical CPUs": os.cpu_count(),
        "Free disk bytes": shutil.disk_usage(ROOT).free, "Ollama": api.call("version")["version"],
    }
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        memory_kb = ctypes.c_ulonglong()
        get_memory = ctypes.windll.kernel32.GetPhysicallyInstalledSystemMemory
        get_memory.argtypes = [ctypes.POINTER(ctypes.c_ulonglong)]
        get_memory.restype = wintypes.BOOL
        if get_memory(ctypes.byref(memory_kb)):
            runtime["Installed RAM bytes"] = memory_kb.value * 1024
    marker = {"labels": labels, "config": config, "corpus": fingerprint(corpus),
              "code": {path.name: digest(path.read_bytes())
                       for path in (Path(__file__), HERE / "retrieval_benchmark.py")},
              "model_digests": {model["id"]: installed.get(model["id"], {}).get("digest")
                                for model in config["models"]}}
    output = HERE / ("smoke_results" if args.smoke else "results")
    checkpoint_dir = cache / fingerprint(marker)
    metadata = {"run": marker, "environment": runtime, "extraction": corpus["extraction"],
                "chunks": len(corpus["chunks"]), "questions": len(questions),
                "date": datetime.now().astimezone().date().isoformat(), "errors": {}}
    results = {}
    for model in models:
        identifier = model["id"]
        checkpoint = checkpoint_dir / (identifier.replace(":", "-") + ".json")
        entry = installed.get(identifier)
        if not entry or not entry.get("digest"):
            metadata["errors"][identifier] = "Model or digest missing from Ollama /api/tags"
            continue
        print(f"Evaluating {identifier}", flush=True)
        try:
            if checkpoint.exists():
                results[identifier] = json.loads(checkpoint.read_text())
                results[identifier]["reused_model_result"] = True
            else:
                embedding_key = {"model": model, "digest": entry["digest"], "corpus": marker["corpus"],
                                 "batch_size": config["batch_size"], "code": marker["code"],
                                 "environment": {k: v for k, v in runtime.items() if k != "Free disk bytes"}}
                result = run_model(api, model, corpus, questions, config,
                                   cache / f"embed-{fingerprint(embedding_key)}")
                results[identifier] = result
                if not any(row["error"] for row in result["questions"]):
                    save_json(checkpoint, result)
        except (ValueError, KeyError, OSError, RuntimeError, requests.RequestException) as exc:
            metadata["errors"][identifier] = f"{type(exc).__name__}: {exc}"
            print(f"{identifier}: {type(exc).__name__}", flush=True)
        finally:
            try:
                api.call("embed", {"model": identifier, "input": [], "keep_alive": 0})
            except (RuntimeError, requests.RequestException):
                print(f"{identifier}: unload request failed", flush=True)
    save_json(output / "run_metadata.json", metadata | {"model_runs": {
        key: {field: value for field, value in item.items() if field != "questions"}
        for key, item in results.items()
    }})
    write_reports(output, results, metadata, NOMIC)
    complete = [item for item in results.values() if not any(q["error"] for q in item["questions"])]
    print(f"Completed {len(complete)}/{len(models)} model evaluations. Outputs: {output}", flush=True)
    return int(len(complete) != len(models))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, RuntimeError) as exc:
        raise SystemExit(str(exc)) from None
