"""Build the static dashboard from the checked-in experiment evidence."""

import base64
import csv
import json
import shutil
from pathlib import Path

DASHBOARD = Path(__file__).resolve().parent
ROOT = DASHBOARD.parent
RESULTS = ROOT / "endsem_results"
REPORT = ROOT / "outputs" / "latex_report"
DIST = DASHBOARD / "dist"
NOTEBOOK = ROOT / "Google_Cluster_2019_Analytics.ipynb"

THRESHOLDS = ("01", "02", "05", "10")
POLICY_FIELDS = (
    "name", "lookback", "percentile", "cpu_headroom_pct", "mem_headroom_pct",
    "windows", "warmup_rate", "cpu_savings", "mem_savings", "cpu_excess_rate",
    "mem_excess_rate", "cpu_exceedance_rate", "mem_exceedance_rate", "objective", "feasible",
)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def csv_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def fields(row, names):
    return {name: row[name] for name in names}


def csv_value(value):
    if not value:
        return None
    if value in ("True", "False"):
        return value == "True"
    try:
        return int(value)
    except ValueError:
        return float(value)


def collect():
    association = read_json(RESULTS / "association/summary.json")
    classification = read_json(RESULTS / "classification/summary.json")
    clustering = read_json(RESULTS / "clustering/summary.json")
    optimization = read_json(RESULTS / "optimization/summary.json")
    summary_tables = ROOT / "outputs/tables"

    itemsets = {
        str(int(threshold)): [
            [json.loads(row["items"]), int(row["support_count"])]
            for row in csv_rows(RESULTS / f"association/itemsets_{threshold}pct_max3.csv")
        ]
        for threshold in THRESHOLDS
    }
    for benchmark in association["benchmark"]:
        group = itemsets[str(round(benchmark["min_support"] * 100))]
        if len(group) != benchmark["itemsets"]:
            raise ValueError("The benchmark and itemset export disagree")

    profiles = (
        "cluster", "test_rows", "test_fraction", "test_median_cpu_ratio_mean",
        "test_median_mem_ratio_mean", "training_center_cpu_ratio_mean",
        "training_center_mem_ratio_mean",
    )
    comparison = ("algorithm", "k", "mean_validation_silhouette", "sd_validation_silhouette",
                  "mean_validation_pairwise_ari", "valid_trials")
    policy_rows = csv_rows(RESULTS / "optimization/validation_policies.csv")
    validation = [
        {key: row[key] if key == "name" else csv_value(row[key]) for key in POLICY_FIELDS}
        for row in policy_rows
    ]
    if sum(row["lookback"] is not None and row["name"] != "fixed_trailing_p95"
           for row in validation) != optimization["candidate_count"]:
        raise ValueError("The validation grid does not match the search summary")

    return {
        "audit": read_json(RESULTS / "data/audit.json"),
        "exports": [
            {"file": row["table_name"], "rows": int(row["row_count"])}
            for row in csv_rows(summary_tables / "01_sampling_systems_audit.csv")
        ],
        "midsem": [float(row["Slack % (Over-provisioned)"])
                   for row in csv_rows(summary_tables / "03_resource_slack_summary.csv")[:2]],
        "association": {
            **fields(association, ("basket_count", "benchmark", "uncapped_10pct", "outcome_rule")),
            "itemsets": itemsets,
        },
        "classification": {
            "selected": classification["selected_mlp"],
            "validation": {name: row["metrics"] for name, row in classification["validation"].items()},
            "test": {name: fields(row, ("metrics", "by_user"))
                     for name, row in classification["test"].items()},
            "examples": classification["examples"],
            "sensitivity": classification["one_feature_sensitivity"],
        },
        "clustering": {
            **fields(clustering, ("selected", "test", "splits")),
            "profiles": [
                {key: csv_value(row[key]) for key in profiles}
                for row in csv_rows(RESULTS / "clustering/cluster_profiles.csv")
            ],
            "validation": [
                {key: row[key] if key == "algorithm" else csv_value(row[key]) for key in comparison}
                for row in csv_rows(RESULTS / "clustering/cluster_validation_summary.csv")
            ],
        },
        "optimization": {
            **fields(optimization, ("candidate_count", "feasible_candidates", "policy_grid",
                                    "validation_objective_gap", "timeline")),
            "test": [fields(row, POLICY_FIELDS) for row in optimization["test"]],
            "validation": validation,
        },
    }


def collect_figures():
    notebook = read_json(NOTEBOOK)
    figures = []
    for entry in read_json(DASHBOARD / "figures.json"):
        source = entry["source"]
        if source.startswith("notebook:"):
            _, cell, output = source.split(":")
            image = notebook["cells"][int(cell)]["outputs"][int(output)]["data"]["image/png"]
            content = base64.b64decode("".join(image))
            filename = f"notebook-{cell}-{output}.png"
        else:
            path = ROOT / source
            content = path.read_bytes()
            filename = path.name
        if content[:4] == b"RIFF" and content[8:12] == b"WEBP":
            filename = Path(filename).with_suffix(".webp").name
        elif not content.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError(f"Expected PNG or WebP image data for {source}")
        figures.append(({**entry, "filename": filename}, content))
    if len({figure["filename"] for figure, _ in figures}) != len(figures):
        raise ValueError("Figure filenames must be unique")
    return figures


def build():
    figures = collect_figures()
    data = collect()
    data["figures"] = [figure for figure, _ in figures]
    assets = DIST / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    for name in ("index.html", "dashboard.css", "app.js", "guide.js"):
        shutil.copyfile(DASHBOARD / name, DIST / name)
    shutil.copyfile(REPORT / "Team32_Project_Report.pdf", assets / "Team32_Project_Report.pdf")
    for figure, content in figures:
        (assets / figure["filename"]).write_bytes(content)
    (DIST / "results.json").write_text(json.dumps(data, separators=(",", ":"), allow_nan=False), encoding="utf-8")
    print(f"Dashboard built in {DIST}")


if __name__ == "__main__":
    build()
