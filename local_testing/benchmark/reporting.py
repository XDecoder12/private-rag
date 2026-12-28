import csv
import json
from pathlib import Path
from zipfile import ZipFile

import matplotlib
import numpy as np
import xlsxwriter
from xlsxwriter.utility import xl_col_to_name

matplotlib.use("Agg")
from matplotlib import pyplot as plt


ACCURACY = {"Hit@1": "hit1", "Hit@3": "hit3", "Hit@5": "hit5", "MRR@5": "mrr5",
            "Recall@5": "recall5", "Precision@5": "precision5", "Hit@10": "hit10", "MRR@10": "mrr10"}
EFFICIENCY = ["Model", "Hit@5 Difference (pp)", "MRR Improvement (%)",
              "Embedding Time Reduction (%)", "Query Latency Reduction (%)",
              "Throughput Improvement (%)"]
QUESTION_FIELDS = ["Model", "test_id", "document", "category", "difficulty", "expected_pages",
                   "retrieved_pages", "first_relevant_rank", *ACCURACY.values(), "query_embedding_ms",
                   "ranking_ms", "total_ms", "error", "ranking_changed", "observation", "timing_samples_ms"]


def average(rows, field):
    return float(np.mean([row[field] for row in rows]))


def comparison(results, metadata):
    models, details, per_document = [], [], []
    for config in metadata["run"]["config"]["models"]:
        identifier = config["id"]
        result = results.get(identifier)
        if result is None:
            continue
        name = config["name"]
        rows = result["questions"]
        details.extend({"Model": name} | row for row in rows)
        if any(row["error"] for row in rows):
            continue
        measurements = [sample[2] for row in rows for sample in row["timing_samples_ms"]]
        model = {"Model": name, "Page Hit@5": average(rows, "hit5"),
                 "Page MRR@5": average(rows, "mrr5"),
                 f"Embedding {metadata['chunks']} chunks": result["embedding_seconds"],
                 "Median query time": float(np.median(measurements)), "Dimensions": config["dimensions"]}
        model.update({name: average(rows, field) for name, field in ACCURACY.items()})
        model.update({"P95 Latency": float(np.percentile(measurements, 95)),
                      "Mean latency": float(np.mean(measurements)),
                      "Chunks/sec": metadata["chunks"] / result["embedding_seconds"]})
        models.append(model)
        by_doc = {"Model": name}
        for index, document in enumerate(metadata["extraction"]):
            subset = [row for row in rows if row["document"] == document]
            label = ("MM Manual", "CDA Rules")[index] if not metadata["run"]["labels"].get("synthetic") else document
            by_doc[f"{label} Hit@5"] = average(subset, "hit5")
            by_doc[f"{label} MRR@5"] = average(subset, "mrr5")
        by_doc["Overall Hit@5"] = model["Page Hit@5"]
        per_document.append(by_doc)
    return models, details, per_document


def relative_rows(models, baseline_name, keys):
    baseline = next((row for row in models if row["Model"] == baseline_name), None)
    rows = []
    if baseline is None:
        return rows
    for model in models:
        values = [model["Model"], (model["Page Hit@5"] - baseline["Page Hit@5"]) * 100]
        for key, sign in zip(keys, (1, -1, -1, 1)):
            base = baseline[key]
            values.append((sign * (model[key] - base) / base or 0.0) if base else None)
        rows.append(dict(zip(EFFICIENCY, values)))
    return rows


def cell_value(value):
    return json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list, tuple)) else value


def write_csv(output, name, rows, fields):
    with (output / name).open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fields)
        writer.writeheader()
        writer.writerows({key: cell_value(row.get(key)) for key in fields} for row in rows)


def format_value(value, heading):
    if value is None:
        return "Unavailable"
    if isinstance(value, str):
        return value
    if heading in EFFICIENCY[2:] or any(word in heading for word in ("Hit@", "Recall@", "Precision@")) and "(pp)" not in heading:
        return f"{value:.2%}"
    if "MRR@" in heading:
        return f"{value:.3f}"
    return f"{value:.2f}" if isinstance(value, float) else str(value)


def best_values(rows, fields):
    return {field: (min if "Latency" in field or "latency" in field or field.startswith("Embedding ")
                    or field == "Median query time" else max)(row[field] for row in rows)
            for field in fields if field not in ("Model", "Dimensions")}


def markdown_table(rows, fields, best=None):
    lines = ["| " + " | ".join(fields) + " |", "|---" + "|---:" * (len(fields) - 1) + "|"]
    for row in rows:
        cells = []
        for heading in fields:
            display = format_value(row.get(heading), heading)
            if best and heading in best and row[heading] == best[heading]:
                display = f"**{display}**"
            cells.append(display)
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def workbook(output, tables, baseline_name):
    path = output / "benchmark_results.xlsx"
    book = xlsxwriter.Workbook(path, {"strings_to_formulas": False, "strings_to_urls": False})
    book.set_calc_mode("auto_except_tables")
    title = book.add_format({"font_name": "Helvetica Neue", "font_size": 14, "bold": True,
                             "font_color": "#233B50", "bottom": 1, "bottom_color": "#A4BFCE"})
    header = book.add_format({"font_name": "Helvetica Neue", "font_size": 10, "bold": True,
                              "font_color": "#233B50", "bg_color": "#F2F2F2", "align": "center",
                              "valign": "vcenter"})
    body = book.add_format({"font_name": "Helvetica Neue", "font_size": 10, "valign": "vcenter"})
    decimal = book.add_format({"font_name": "Helvetica Neue", "font_size": 10, "num_format": "0.00"})
    percent = book.add_format({"font_name": "Helvetica Neue", "font_size": 10, "num_format": "0.00%"})
    ranking = book.add_format({"font_name": "Helvetica Neue", "font_size": 10, "num_format": "0.000"})
    best_style = book.add_format({"bold": True, "bg_color": "#DCECF3", "font_color": "#233B50"})
    summary_rows = tables["Executive Summary"][0]
    baseline_index = next((i for i, row in enumerate(summary_rows, 6) if row["Model"] == baseline_name), None)
    source_indices = {row["Model"]: i for i, row in enumerate(summary_rows, 6)}
    for name, (rows, fields) in tables.items():
        sheet = book.add_worksheet(name)
        sheet.hide_gridlines(2)
        sheet.set_column(0, 0, 2)
        sheet.write(1, 1, ("Synthetic smoke test" if output.name == "smoke_results" else
                           "ONGC embedding benchmark") if name == "Executive Summary" else name, title)
        for column in range(2, len(fields) + 1):
            sheet.write_blank(1, column, None, title)
        sheet.write(2, 1, name, body)
        sheet.set_landscape()
        sheet.set_margins(0.25, 0.25, 0.25, 0.25)
        sheet.fit_to_pages(1, 0)
        sheet.freeze_panes(5, 2)
        sheet.repeat_rows(0, 4)
        sheet.autofilter(4, 1, 4 + len(rows), len(fields))
        for col, field in enumerate(fields, 1):
            width = max([len(field) + 3, 15] + [len(str(cell_value(row.get(field)))) + 3
                         for row in rows if isinstance(row.get(field), (str, list, dict))])
            sheet.set_column(col, col, min(width, 76))
            sheet.write(4, col, field, header)
            for index, row in enumerate(rows, 5):
                value = row.get(field)
                display = format_value(value, field)
                style = (percent if display.endswith("%") and isinstance(value, (float, int))
                         else ranking if "MRR@" in field else decimal if isinstance(value, float) else body)
                if name == "Efficiency Comparison" and col > 1:
                    excel_row = source_indices[row["Model"]]
                    source_col = {2: "C", 3: "D", 4: "E", 5: "F", 6: None}[col]
                    if source_col:
                        current = f"'Executive Summary'!{source_col}{excel_row}"
                        base = f"'Executive Summary'!{source_col}{baseline_index}"
                    else:
                        letter = xl_col_to_name(tables["Model Comparison"][1].index("Chunks/sec") + 1)
                        current = f"'Model Comparison'!{letter}{excel_row}"
                        base = f"'Model Comparison'!{letter}{baseline_index}"
                    delta = f"{base}-{current}" if col in (4, 5) else f"{current}-{base}"
                    formula = f"=({delta})*100" if col == 2 else f'=IFERROR(({delta})/{base},"n.a.")'
                    sheet.write_formula(index, col, formula, decimal if col == 2 else percent,
                                        value if value is not None else "n.a.")
                elif value is not None:
                    sheet.write(index, col, cell_value(value), style)
            if rows and name in ("Executive Summary", "Model Comparison", "Document-wise Results") and col > 1 and field != "Dimensions":
                letter = xl_col_to_name(col)
                extreme = "MIN" if field in ("P95 Latency", "Mean latency", "Median query time") or field.startswith("Embedding ") else "MAX"
                sheet.conditional_format(5, col, 4 + len(rows), col, {
                    "type": "formula", "criteria": f"={letter}6={extreme}({letter}$6:{letter}${5 + len(rows)})",
                    "format": best_style,
                })
    book.close()
    with ZipFile(path) as archive:
        assert archive.testzip() is None
        assert sum(name.startswith("xl/worksheets/sheet") and name.endswith(".xml")
                   for name in archive.namelist()) == len(tables)


def images(output, models, documents, primary, footer, title):
    background, foreground = "#171B21", "#F1F4F7"
    plt.rcParams.update({"font.family": "DejaVu Sans", "text.color": foreground})
    fig, ax = plt.subplots(figsize=(15, 5), facecolor=background)
    ax.set_axis_off()
    ax.text(0, 1.03, title, fontsize=22, fontweight="bold", transform=ax.transAxes)
    best = best_values(models, primary)
    labels = primary[:3] + [primary[3].replace("Embedding ", "Embedding\n") + " (s)",
                               primary[4] + "\n(ms)", primary[5]]
    table = ax.table(cellText=[[format_value(row[key], key) for key in primary] for row in models],
                     colLabels=labels, colWidths=[0.24, .135, .135, .18, .18, .13],
                     cellLoc="right", bbox=[0, .19, 1, .69])
    table.auto_set_font_size(False)
    table.set_fontsize(11)
    for (r, c), cell in table.get_celld().items():
        cell.set_edgecolor(background)
        cell.set_facecolor("#303942" if r == 0 else "#222830")
        text = cell.get_text()
        text.set_color(foreground)
        if r == 0 or c == 0:
            text.set_horizontalalignment("left" if c == 0 else "right")
        if r == 0 or (primary[c] in best and models[r - 1][primary[c]] == best[primary[c]]):
            text.set_fontweight("bold")
    ax.text(0, .06, footer, fontsize=10, color="#BEC9D1", transform=ax.transAxes)
    fig.savefig(output / "benchmark_summary.png", dpi=200, bbox_inches="tight", pad_inches=.4)
    plt.close(fig)
    chart_dir = output / "charts"
    chart_dir.mkdir(exist_ok=True)
    for heading, label, name in [
        ("Page Hit@5", "Page Hit@5 (%)", "hit5"), ("Page MRR@5", "Page MRR@5", "mrr5"),
        (primary[3], "Embedding time (s)", "embedding_time"),
        ("Median query time", "Median retrieval latency (ms)", "median_latency"),
        ("Chunks/sec", "Embedding throughput (chunks/s)", "throughput"),
        ("document", "Document-wise Page Hit@5 (%)", "document_hit5"),
    ]:
        fig, ax = plt.subplots(figsize=(9, 4), facecolor=background)
        ax.set_facecolor(background)
        ax.tick_params(colors=foreground)
        if heading == "document":
            keys = [key for key in documents[0] if key.endswith("Hit@5") and key != "Overall Hit@5"]
            positions = np.arange(len(models))
            for index, key in enumerate(keys):
                ax.barh(positions + index * .28, [row[key] * 100 for row in documents], .28,
                        label=key.removesuffix(" Hit@5"), color=("#91C8E2", "#D6AA79")[index])
            ax.set_yticks(positions + .14, [row["Model"] for row in models])
            ax.legend(labelcolor="#171B21", facecolor="white")
        else:
            ax.barh([row["Model"] for row in models],
                    [row[heading] * (100 if heading == "Page Hit@5" else 1) for row in models],
                    color="#91C8E2")
        if "(%)" in label:
            ax.set_xlim(0, 100)
        ax.set_xlabel(label, color=foreground)
        if output.name == "smoke_results":
            ax.set_title("Synthetic smoke test", color=foreground)
        ax.invert_yaxis()
        fig.savefig(chart_dir / (name + ".png"), dpi=180, bbox_inches="tight", pad_inches=.3)
        plt.close(fig)


def write_reports(output, results, metadata, baseline_id):
    primary = ["Model", "Page Hit@5", "Page MRR@5", f"Embedding {metadata['chunks']} chunks",
               "Median query time", "Dimensions"]
    extended = ["Model", *ACCURACY, "P95 Latency", "Chunks/sec", "Mean latency"]
    models, details, documents = comparison(results, metadata)
    baseline = next(model["name"] for model in metadata["run"]["config"]["models"] if model["id"] == baseline_id)
    relative = relative_rows(models, baseline, ["Page MRR@5", primary[3], primary[4], "Chunks/sec"])
    failures = [row for row in details if row.get("error") or row.get("hit5") == 0]
    strategy_fields = ["Retrieval Strategy", "Hit@5", "MRR@5", "Recall@5", "Median Latency", "Status"]
    strategies = [{"Retrieval Strategy": "Production retriever", "Status": "Pending separate benchmark"}]
    synthetic = metadata["run"]["labels"].get("synthetic", False)
    hybrid_path = output / "hybrid_metrics.json"
    hybrid = json.loads(hybrid_path.read_text(encoding="utf-8")) if not synthetic and hybrid_path.exists() else {}
    if hybrid.get("labels") != metadata["run"]["labels"] or hybrid.get("corpus") != metadata["run"]["corpus"]:
        hybrid = {}
    if hybrid:
        strategies = hybrid["rows"]

    title = "Synthetic smoke test" if synthetic else "ONGC embedding retrieval benchmark"
    methods = [
        ("Objective", "Measure page retrieval quality and embedding efficiency across the combined corpus."),
        ("Ground truth", "Synthetic fixtures" if synthetic else "Locally reviewed and frozen before inference."),
        ("Ranking", "Exact cosine similarity, stable chunk order for ties, then unique document and physical page pairs."),
        ("Precision@5", "Fixed denominator of five, including when fewer pages are available."),
        ("Latency", "Query embedding plus exact cosine scoring, sorting and page deduplication. Aggregated across passes."),
        ("Accuracy", "First successful ranking per question. Repeated rankings are checked for changes."),
        ("Embedding time", "Sum of batch wall times with explicit warm-up, extraction and checkpoint I/O excluded."),
        ("Extraction", "Production extractor uses financial keywords to select table candidates. No OCR."),
        ("Resources", "See run metadata for installed model size and Ollama resident VRAM. Peak RAM was not profiled."),
    ]
    for model in metadata["run"]["config"]["models"]:
        methods.append((model["name"], f"Document prefix {model['document_prefix']!r}, query prefix {model['query_prefix']!r}"))
    pages = sum(row["physical_pages"] for row in metadata["extraction"].values())
    page_label = "fixture pages" if synthetic else "PDF pages"
    footer = (f"{len(metadata['extraction'])} documents  /  {pages} {page_label}  /  {metadata['chunks']} chunks  /  "
              f"{metadata['questions']} questions  /  Top-K = 5  /  Local Ollama and NumPy  /  {metadata['date']}")
    document_fields = list(documents[0]) if documents else ["Model"]
    tables = {
        "Executive Summary": (models, primary),
        "Model Comparison": (models, extended),
        "Efficiency Comparison": (relative, EFFICIENCY),
        "Document-wise Results": (documents, document_fields),
        "Question-wise Results": (details, QUESTION_FIELDS),
        "Failed Test Cases": (failures, QUESTION_FIELDS),
        "Retrieval Strategy Comparison": (strategies, strategy_fields),
        "Methodology": ([{"Item": key, "Method": value} for key, value in methods], ["Item", "Method"]),
        "Environment Details": ([{"Item": key, "Value": value} for key, value in metadata["environment"].items()], ["Item", "Value"]),
    }
    for filename, tab in [
        ("document_wise_results.csv", "Document-wise Results"), ("question_wise_results.csv", "Question-wise Results"),
        ("failed_questions.csv", "Failed Test Cases"), ("retrieval_strategy_comparison.csv", "Retrieval Strategy Comparison"),
        ("efficiency_comparison.csv", "Efficiency Comparison"),
    ]:
        write_csv(output, filename, *tables[tab])
    write_csv(output, "model_comparison.csv", models, list(dict.fromkeys(primary + extended)))
    errors = metadata["errors"] | {item["model"]["id"]: "Query pass failed" for item in results.values()
                                  if any(q["error"] for q in item["questions"])}
    lines = [f"# {title}", "", footer, "", "Embedding time is in seconds. Query latency is in milliseconds."]
    for heading, rows, fields, best in [
        ("Primary comparison", models, primary, best_values(models, primary) if models else None),
        ("Extended comparison", models, extended, None), ("Relative to Nomic Embed Text", relative, EFFICIENCY, None),
        ("Document-wise comparison", documents, document_fields, None),
    ]:
        lines.extend(["", f"## {heading}", "", markdown_table(rows, fields, best) if rows else "Unavailable."])

    lines.extend(["", "## Retrieval strategy comparison", "",
                  markdown_table(strategies, strategy_fields),
                  "", hybrid.get("methodology", "Production retrieval evaluation is pending.")])
    lines.extend(["", "## Methodology", ""] + [f"- **{key}**. {value}" for key, value in methods])
    lines.extend(["", "## Coverage and failed queries", "",
                  f"{len(failures)} model-question rows missed at rank five or had query errors."])
    for filename, extracted in metadata["extraction"].items():
        if "empty_pages" in extracted:
            lines.append(f"- {filename} yielded {extracted['extracted_pages']}/{extracted['physical_pages']} "
                         f"extractable pages, {extracted['text_chunks']} text chunks and "
                         f"{extracted['table_chunks']} table chunks. Empty pages "
                         f"{extracted['empty_pages'] or 'none'}. Table warnings "
                         f"{extracted['table_warning_pages'] or 'none'}.")
    for model in models:
        name = model["Model"]
        missed = [row for row in failures if row["Model"] == name and not row["error"]]
        absent = sum(row["observation"].startswith("Expected document absent") for row in missed)
        table_misses = sum("table" in row["category"].casefold() for row in missed)
        lines.append(f"- {name} missed {len(missed)} questions. The expected document was absent "
                     f"from the top five for {absent}, and {len(missed) - absent} retrieved the correct "
                     f"document on other pages. {table_misses} misses involved table-based questions. "
                     "The results do not establish the cause of these misses.")
    if not synthetic:
        lines.extend(["", "Each question has one verified supporting physical page. Recall@5 therefore "
                      "equals Hit@5 on this dataset. Equivalent passages outside the labeled pages "
                      "receive no credit. This single-machine experiment does not measure peak memory "
                      "or establish performance on other corpora."])
    lines.extend(f"- {name} — {message}" for name, message in errors.items())
    lines.extend(["", "See run_metadata.json for extraction gaps and configurations and failed_questions.csv for retrieval observations."])
    if len(models) == len(metadata["run"]["config"]["models"]) and not synthetic:
        quality = max(models, key=lambda row: (row["Page Hit@5"], row["Page MRR@5"], -row["Median query time"]))
        fastest = min(models, key=lambda row: row["Median query time"])
        lines.extend(["", "## Model recommendation", "",
                      f"Prefer {quality['Model']} when page coverage is the priority. It achieved "
                      f"{quality['Page Hit@5']:.2%} Hit@5 and {quality['Page MRR@5']:.3f} MRR@5, with "
                      f"{quality['Median query time']:.2f} ms median query latency. "
                      f"For CPU deployment, start with {fastest['Model']}, which achieved "
                      f"{fastest['Page Hit@5']:.2%} Hit@5 and {fastest['Page MRR@5']:.3f} MRR@5 "
                      f"at the lowest median query latency of {fastest['Median query time']:.2f} ms. "
                      "Compare Ollama VRAM and model sizes in run_metadata.json against the deployment hardware."])
    (output / "benchmark_summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    workbook(output, tables, baseline)
    if models:
        images(output, models, documents, primary, footer, title)
