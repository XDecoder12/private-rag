"""Run the hardcoded answer pipeline for all three embedding models."""

import argparse
import contextlib
import io
import json
import time
from pathlib import Path
from unittest.mock import patch

from generation.updated_rag_pipeline_v6 import RAGPipeline


MODELS = ("nomic", "qwen3", "bge-m3")

# Reference facts were checked against the indicated PDF pages before the run.
CASES = (
    ("Operations and units", "In the FY 2021-22 report, what daily polymer injection facility capacity was planned for Phase I?", "550 m³/day", "ar21-22.pdf:46"),
    ("Exploration result", "What natural gas flow rate was measured in the Hatta #3 exploratory well, according to ONGC's FY 2021-22 report?", "62,044 m³/day", "ar21-22.pdf:58"),
    ("Standalone audited line item", "How much did ONGC pay its auditors for certification and other services in FY 2022-23, according to the standalone accounts?", "INR 16.14 million", "ar22-23.pdf:309"),
    ("ESG table and unit", "What was ONGC's overall surface-water withdrawal in FY 2022-23, in kilolitres?", "7,940,772 kilolitres", "ar22-23.pdf:137"),
    ("Prior-year emissions column", "What figure did the FY 2022-23 annual report give for FY 2021-22 Scope 2 emissions, and in what unit?", "210,000 tCO2e, for FY 2021-22", "ar22-23.pdf:138"),
    ("Two related operational counts", "In FY 2023-24, how many ER pilot or preliminary screening reports had ONGC submitted to DGH by 31 March, and how many ER pilots had already been approved?", "33 submitted and 17 already approved in Phase I", "ar23-24.pdf:71"),
    ("Named entity and date", "What was the name of the first crude-oil tanker flagged off from ONGC's Krishna Godavari deepwater block, and on what date, according to the FY 2023-24 report?", "Swarna Sindhu, 2 March 2024", "ar23-24.pdf:8"),
    ("Consolidated financial metric", "What was ONGC Group's EBITDA in FY 2023-24, in INR million?", "INR 1,150,573 million", "ar23-24.pdf:189"),
    ("Renewable capacity and target date", "What total renewable power capacity was ONGC aiming for, and by what year, according to the FY 2024-25 report?", "10 GW by 2030", "ar24-25.pdf:66"),
    ("Cybersecurity controls and workload", "In its FY 2024-25 report, what operating schedule did ONGC give for its Information Security Operations Centre and how many events did it handle per day on average?", "24×7, more than 2.1 billion events per day on average", "ar24-25.pdf:110"),
    ("Cross-report numeric comparison", "Compare ONGC's Scope 2 emissions in FY 2024-25 and FY 2025-26, citing each year's own report.", "498,787 and 431,535.83 (or 431,536) metric tonnes CO2e, respectively, using both reports", "ar24-25.pdf:66; ar25-26.pdf:62"),
    ("Year-on-year calculation", "How did ONGC's standalone profit after tax change year-on-year from FY 2023-24 to FY 2024-25? Include both values and the percentage change.", "INR 405,260 million to INR 356,103 million, about a 12.13% decrease", "ar24-25.pdf:223"),
    ("Latest-year exact ESG value", "What were ONGC's Scope 3 greenhouse gas emissions in FY 2025-26, in metric tonnes CO2 equivalent?", "17,111,980 MTCO2e", "ar25-26.pdf:63"),
    ("Unavailable report year", "What was ONGC standalone EBITDA in FY 2033-34?", None, None),
    ("Unavailable detail in an existing report", "What is the serial number of the physical computer running ONGC DARPAN's main visualization display, according to the FY 2023-24 report?", None, None),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    pipelines = {model: RAGPipeline(model) for model in MODELS}
    rows = json.loads(args.output.read_text(encoding="utf-8")) if args.resume else []
    completed = {(row["number"], row["model"]) for row in rows if "error" not in row}
    pending = args.output.with_suffix(".tmp")

    def progress(status):
        tally = "  |  ".join(
            f"{model:6} {sum(name == model for _, name in completed):2}/{len(CASES)}"
            for model in MODELS
        )
        print(f"{tally}  |  {status}", flush=True)

    for number, (category, question, expected, reference) in enumerate(CASES, start=1):
        rotation = (number - 1) % len(MODELS)
        for model in MODELS[rotation:] + MODELS[:rotation]:
            if (number, model) in completed:
                continue
            pipeline = pipelines[model]
            original_retrieve = pipeline.retriever.retrieve
            retrieved = []
            retrieval_seconds = 0.0

            def record_retrieval(*call_args, **call_kwargs):
                nonlocal retrieval_seconds
                started = time.perf_counter()
                hits = original_retrieve(*call_args, **call_kwargs)
                retrieval_seconds += time.perf_counter() - started
                retrieved.extend(hits)
                return hits

            progress(f"Running Q{number:02d} - {model}")
            started = time.perf_counter()
            row = dict(number=number, model=model, category=category, question=question,
                       expected=expected, reference=reference)
            try:
                with patch.object(pipeline.retriever, "retrieve", record_retrieval):
                    with contextlib.redirect_stdout(io.StringIO()):
                        row["result"] = pipeline.ask(question, top_k=5)
                completed.add((number, model))
            except Exception as error:
                row["error"] = f"{type(error).__name__}: {error}"
            row["seconds"] = round(time.perf_counter() - started, 3)
            row["retrieval_seconds"] = round(retrieval_seconds, 3)
            row["retrieved"] = retrieved
            rows = [item for item in rows if (item["number"], item["model"]) != (number, model)]
            rows.append(row)
            pending.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
            pending.replace(args.output)
            progress(f"Q{number:02d} - {model}: {row.get('error', str(row['seconds']) + 's')}")

    if len(completed) != len(CASES) * len(MODELS):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
