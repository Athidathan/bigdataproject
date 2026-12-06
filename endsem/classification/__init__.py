"""Submission-time prediction of whether the recorded terminal outcome is FINISH."""

import csv
import html
import json
from functools import reduce
from math import log, pi
from time import perf_counter

import numpy as np
from pyspark.ml import Pipeline
from pyspark.ml.classification import DecisionTreeClassifier, MultilayerPerceptronClassifier
from pyspark.ml.feature import OneHotEncoder, StandardScaler, StringIndexer, VectorAssembler
from pyspark.ml.functions import vector_to_array
from pyspark.sql import functions as F
from sklearn.metrics import auc, average_precision_score, precision_recall_curve, roc_auc_score

from endsem.contracts import FEATURES, SEED
from endsem.runtime import read

CATEGORICAL = ("scheduling_class", "scheduler", "vertical_scaling")
SPLITS = ("train", "validation", "test")
CLASS_NAMES = ("FINISH", "NON_FINISH")
SCORE_COLUMNS = ("prediction", "score_finish", "score_non_finish", "rank_score")
PREDICTION_COLUMNS = ("collection_id", "label", "outcome", "submit_time", "seen_user", *SCORE_COLUMNS)


def _pipeline():
    indexed = [f"{name}_index" for name in CATEGORICAL]
    encoded = [f"{name}_onehot" for name in CATEGORICAL]
    return Pipeline(stages=[
        StringIndexer(
            inputCols=list(CATEGORICAL), outputCols=indexed,
            handleInvalid="keep", stringOrderType="alphabetAsc",
        ),
        OneHotEncoder(inputCols=indexed, outputCols=encoded, dropLast=False),
        VectorAssembler(inputCols=["priority"], outputCol="priority_vector"),
        StandardScaler(
            inputCol="priority_vector", outputCol="priority_scaled",
            withMean=True, withStd=True,
        ),
        VectorAssembler(
            inputCols=["priority_scaled", *encoded, "is_child_job", "has_machine_limit"],
            outputCol="features",
        ),
    ])


def _metrics(rows):
    actual = np.array([int(row.label) for row in rows])
    predicted = np.array([int(row.prediction) for row in rows])
    ranking = np.array([float(row.rank_score) for row in rows])
    if not np.isfinite(ranking).all():
        raise ValueError("Classification produced a non-finite ranking score")
    matrix = [
        [int(np.count_nonzero((actual == answer) & (predicted == guess))) for guess in (0, 1)]
        for answer in (0, 1)
    ]
    total = len(rows)
    per_class = {}
    if total:
        for label, name in enumerate(CLASS_NAMES):
            other = 1 - label
            tp, fp = matrix[label][label], matrix[other][label]
            fn, tn = matrix[label][other], matrix[other][other]
            per_class[name] = {
                "precision": tp / (tp + fp) if tp + fp else 0.0,
                "recall": tp / (tp + fn) if tp + fn else 0.0,
                "f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else 0.0,
                "specificity": tn / (tn + fp) if tn + fp else None,
                "support": tp + fn,
            }

    roc_auc = pr_auc = ap = None
    positive_count = sum(matrix[1])
    if 0 < positive_count < total:
        precision, recall, _ = precision_recall_curve(actual, ranking)
        roc_auc = float(roc_auc_score(actual, ranking))
        pr_auc = float(auc(recall, precision))
        ap = float(average_precision_score(actual, ranking))
    return {
        "rows": total,
        "positive_count": positive_count,
        "positive_prevalence": positive_count / total if total else None,
        "confusion_matrix": matrix,
        "accuracy": (matrix[0][0] + matrix[1][1]) / total if total else None,
        "macro_f1": sum(m["f1"] for m in per_class.values()) / 2 if total else None,
        "specificity": per_class.get("NON_FINISH", {}).get("specificity"),
        "roc_auc": roc_auc,
        "pr_auc": pr_auc,
        "average_precision": ap,
        "per_class": per_class,
    }


def _majority(counts):
    ratio = counts[1] / sum(counts)
    majority_label = float(counts[1] > counts[0])

    def transform(frame):
        return (frame.withColumn("prediction", F.lit(majority_label))
                .withColumn("score_finish", F.lit(1 - ratio))
                .withColumn("score_non_finish", F.lit(ratio))
                .withColumn("rank_score", F.lit(ratio)))

    return transform


def _gaussian_nb(train, width, counts):
    """Fit Gaussian sufficient statistics in Spark and floor degenerate variances."""
    values = train.select("label", vector_to_array("features").alias("values"))
    values = values.select("label", *[F.col("values")[i].alias(f"x{i}") for i in range(width)])
    statistics = values.groupBy("label").agg(*[
        expression
        for i in range(width)
        for expression in (
            F.avg(f"x{i}").alias(f"mean_{i}"),
            F.var_pop(f"x{i}").alias(f"var_{i}"),
        )
    ]).collect()
    by_label = {int(row.label): row for row in statistics}
    # The epsilon is on the encoded feature scale, where priority has unit variance.
    epsilon = 1e-9
    normalizers = {}
    for label, row in by_label.items():
        variance = [row[f"var_{i}"] + epsilon for i in range(width)]
        offset = log(counts[label] / sum(counts)) - 0.5 * sum(log(2 * pi * v) for v in variance)
        terms = [(float(row[f"mean_{i}"]), -0.5 / variance[i]) for i in range(width)]
        normalizers[label] = offset, terms

    def transform(frame):
        frame = frame.withColumn("_features", vector_to_array("features"))
        log_density = {}
        for label, (offset, terms) in normalizers.items():
            summands = [
                F.pow(F.col("_features")[i] - mean, 2) * coefficient
                for i, (mean, coefficient) in enumerate(terms)
            ]
            log_density[label] = reduce(lambda a, b: a + b, summands, F.lit(offset))
        frame = frame.withColumn("rank_score", log_density[1] - log_density[0])
        odds = F.col("rank_score")
        tail = F.exp(-F.abs(odds))
        return (frame.withColumn("score_non_finish", F.when(odds >= 0, 1 / (1 + tail)).otherwise(tail / (1 + tail)))
                .withColumn("score_finish", F.when(odds >= 0, tail / (1 + tail)).otherwise(1 / (1 + tail)))
                .withColumn("prediction", (odds > 0).cast("double")))

    return transform


def _spark_scores(model):
    def transform(frame):
        scored = model.transform(frame).withColumn("_scores", vector_to_array("probability"))
        return (scored.withColumn("score_finish", F.col("_scores")[0])
                .withColumn("score_non_finish", F.col("_scores")[1])
                .withColumn("rank_score", F.col("score_non_finish")))

    return transform


def _case(row):
    return {
        "collection_id": int(row.collection_id),
        "submit_time": int(row.submit_time),
        "actual": CLASS_NAMES[int(row.label)],
        "observed_outcome": row.outcome,
        "prediction": CLASS_NAMES[int(row.prediction)],
        "scores": dict(zip(CLASS_NAMES, (row.score_finish, row.score_non_finish))),
        "features": {name: row[name] for name in FEATURES},
    }


def _case_studies(spark, examples, ordered, pipeline, transform):
    chosen = {
        "first_correct_positive": next((row for row in ordered if row.label == row.prediction == 1), None),
        "first_misclassified": next((row for row in ordered if row.label != row.prediction), None),
    }
    cases = {name: _case(row) if row is not None else None for name, row in chosen.items()}
    alternatives = {}
    for train_row in examples.where(F.col("split") == "train").select(*FEATURES).distinct().collect():
        values = tuple(train_row[name] for name in FEATURES)
        for i, name in enumerate(FEATURES):
            alternatives.setdefault((name, values[:i] + values[i + 1:]), set()).add(values[i])

    # Use an observed training feature combination and change exactly one field.
    studies = []
    candidates = list(chosen.items()) + [("earliest_supported_test_job", row) for row in ordered]
    for role, row in candidates:
        if role not in chosen and studies:
            break
        if row is None:
            continue
        values = tuple(row[name] for name in FEATURES)
        for i, name in enumerate(FEATURES):
            observed = alternatives.get((name, values[:i] + values[i + 1:]), set()) - {values[i]}
            if observed:
                alternative = min(observed, key=lambda x: (abs(x - values[i]), x))
                studies.append((role, row, name, alternative))
                break
    inputs, sensitivity = [], []
    for study_id, (role, row, feature, new_value) in enumerate(studies):
        changed = {name: row[name] for name in FEATURES}
        changed[feature] = new_value
        inputs.append({"study_id": study_id, **changed})
        sensitivity.append({
            "case": role,
            "collection_id": row.collection_id,
            "feature": feature,
            "from_value": row[feature],
            "to_value": new_value,
            "original_prediction": CLASS_NAMES[int(row.prediction)],
            "original_scores": dict(zip(CLASS_NAMES, (row.score_finish, row.score_non_finish))),
        })
    if inputs:
        changed_rows = transform(pipeline.transform(spark.createDataFrame(inputs))).select(
            "study_id", *SCORE_COLUMNS
        ).collect()
        for row in changed_rows:
            result = sensitivity[row.study_id]
            result["changed_prediction"] = CLASS_NAMES[int(row.prediction)]
            result["changed_scores"] = dict(zip(CLASS_NAMES, (row.score_finish, row.score_non_finish)))
            result["change_in_non_finish_score"] = row.score_non_finish - result["original_scores"]["NON_FINISH"]
    return cases, sensitivity


def _write_outputs(out, result):
    (out / "summary.json").write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    fields = [
        "split", "model", "user_group", "rows", "positive_prevalence", "accuracy", "macro_f1",
        "specificity", "roc_auc", "pr_auc", "average_precision", "tn", "fp", "fn", "tp",
    ]
    with (out / "metrics.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for split, models in (("validation", result["validation"]), ("test", result["test"])):
            for name, model in models.items():
                groups = {"all": model["metrics"], **model.get("by_user", {})}
                for group, metrics in groups.items():
                    (tn, fp), (fn, tp) = metrics["confusion_matrix"]
                    writer.writerow({
                        "split": split, "model": name, "user_group": group,
                        "tn": tn, "fp": fp, "fn": fn, "tp": tp,
                        **{key: metrics[key] for key in fields if key in metrics},
                    })

    def fmt(value):
        return "—" if value is None else f"{value:.4f}"

    metric_keys = ("accuracy", "macro_f1", "roc_auc", "pr_auc", "specificity")
    table = "".join(
        "<tr>" + "".join(f"<td>{text}</td>" for text in [html.escape(name), *(fmt(model["metrics"][key]) for key in metric_keys)]) + "</tr>"
        for name, model in result["test"].items()
    )
    cases = []
    input_rows = []
    for key, label in (("first_correct_positive", "First correct positive"), ("first_misclassified", "First error")):
        case = result["examples"][key]
        if case:
            cases.append([
                label, f'{case["collection_id"]}', case["observed_outcome"], case["prediction"],
                fmt(case["scores"]["FINISH"]), fmt(case["scores"]["NON_FINISH"]),
            ])
            input_rows.append([label, *(f'{case["features"][name]:g}' for name in FEATURES)])
        else:
            cases.append([label, "—", "—", "—", "—", "—"])
    case_table = "".join(
        "<tr>" + "".join(f"<td>{text}</td>" for text in row) + "</tr>" for row in cases
    )
    input_table = "".join(
        "<tr>" + "".join(f"<td>{text}</td>" for text in row) + "</tr>" for row in input_rows
    )
    n_test = result["splits"]["test"]["rows"]
    prevalence = result["test"][result["selected_mlp"]]["metrics"]["positive_prevalence"]
    (out / "executed_output.html").write_text(f"""<!DOCTYPE html>
<html lang="en"><meta charset="utf-8"><title>Submission-time classification results</title>
<style>
* {{ box-sizing: border-box; }} body {{ margin: 0; padding: 50px 64px; color: #182c35;
background: #f6f8f7; font: 17px 'Segoe UI', sans-serif; }} main {{ max-width: 1140px; margin: auto; }}
h1 {{ margin: 0 0 10px; font-size: 42px; letter-spacing: -.04em; }} h2 {{ font-size: 23px; margin: 25px 0 10px; }}
p {{ margin: 0 0 19px; color: #415760; }} table {{ width: 100%; border-collapse: collapse; background: #fff; }}
th, td {{ padding: 12px 14px; border-bottom: 1px solid #dce7e3; text-align: right; font-variant-numeric: tabular-nums; }}
th {{ background: #1d5249; color: #fff; font-weight: 600; }} th:first-child, td:first-child {{ text-align: left; }}
footer {{ margin-top: 17px; color: #415760; font-size: 15px; }}
</style><main>
<h1>Submission-time classification</h1>
<p>Apache Spark {html.escape(result["spark_version"])} · Chronological test set · {n_test:,} jobs · Non-FINISH prevalence {fmt(prevalence)}</p>
<h2>Held-out model performance</h2>
<table><thead><tr><th>Model</th><th>Accuracy</th><th>Macro-F1</th><th>ROC-AUC</th><th>PR-AUC</th><th>Specificity</th></tr></thead><tbody>{table}</tbody></table>
<h2>{html.escape(result["selected_mlp"])} scored examples</h2>
<table><thead><tr><th>Selection</th><th>Collection ID</th><th>Observed outcome</th><th>Prediction</th><th>FINISH score</th><th>Non-FINISH score</th></tr></thead><tbody>{case_table}</tbody></table>
<h2>Model inputs at submission</h2>
<table><thead><tr><th>Selection</th><th>Priority</th><th>Scheduling class</th><th>Scheduler</th><th>Vertical scaling</th><th>Child job</th><th>Machine limit</th></tr></thead><tbody>{input_table}</tbody></table>
<footer>Rows and scores generated by the end-semester Spark classification run. Summary seed {SEED}.</footer>
</main></html>""", encoding="utf-8")


def run(spark, data, out):
    started = perf_counter()
    out.mkdir(parents=True, exist_ok=True)
    examples = read(spark, data / "job_examples")
    profiles = examples.groupBy("split").agg(
        F.count("*").alias("rows"),
        F.sum(F.when(F.col("label") == 1, 1).otherwise(0)).alias("positive_count"),
        F.min("submit_time").alias("first_submit_time"),
        F.max("submit_time").alias("last_submit_time"),
        F.max("terminal_time").alias("last_terminal_time"),
    ).collect()
    by_split = {row.split: row.asDict() for row in profiles}
    if set(by_split) != set(SPLITS):
        raise ValueError("Classification requires train, validation, and test splits")
    for earlier, later in zip(SPLITS, SPLITS[1:]):
        if by_split[earlier]["last_terminal_time"] >= by_split[later]["first_submit_time"]:
            raise ValueError("Classification splits must have disjoint chronological outcome and submission times")
    split_summary = {split: by_split[split] for split in SPLITS}
    train_raw = examples.where(F.col("split") == "train")
    n_positive = split_summary["train"]["positive_count"]
    counts = [split_summary["train"]["rows"] - n_positive, n_positive]
    if min(counts) == 0:
        raise ValueError("Classification training requires both outcome classes")
    users = (train_raw.where(F.col("user").isNotNull() & (F.length(F.trim(F.col("user"))) > 0))
             .select("user").distinct().withColumn("seen_user", F.lit(True)))
    pipeline = _pipeline().fit(train_raw)
    encoded = (pipeline.transform(examples)
               .select("label", "outcome", "split", "user", "collection_id", "submit_time", "features", *FEATURES)
               .join(F.broadcast(users), "user", "left")
               .fillna(False, subset=["seen_user"])
               .persist())
    try:
        train = encoded.where(F.col("split") == "train")
        validation = encoded.where(F.col("split") == "validation")
        test = encoded.where(F.col("split") == "test")
        width = train.select("features").first().features.size
        validation_report = {}
        fitted = {}
        architectures = {
            "MLP [8]": [width, 8, 2],
            "MLP [16]": [width, 16, 2],
        }
        fitters = {
            "Majority": lambda: _majority(counts),
            "Gini tree": lambda: _spark_scores(DecisionTreeClassifier(
                impurity="gini", maxDepth=5, seed=SEED,
            ).fit(train)),
            "Gaussian NB": lambda: _gaussian_nb(train, width, counts),
        }
        for name, layers in architectures.items():
            fitters[name] = lambda layers=layers: _spark_scores(MultilayerPerceptronClassifier(
                layers=layers, seed=SEED, maxIter=100, blockSize=128, solver="l-bfgs",
            ).fit(train))

        for name, fit in fitters.items():
            mark = perf_counter()
            fitted[name] = fit()
            fit_seconds = perf_counter() - mark
            mark = perf_counter()
            scored = fitted[name](validation).select("label", "prediction", "rank_score").collect()
            validation_report[name] = {
                "fit_seconds": fit_seconds,
                "evaluation_seconds": perf_counter() - mark,
                "metrics": _metrics(scored),
            }
        selected = max(architectures, key=lambda name: (validation_report[name]["metrics"]["macro_f1"], -architectures[name][1]))
        test_report = {}
        with (out / "test_predictions.csv").open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(("model", *PREDICTION_COLUMNS))
            for name in ("Majority", "Gini tree", "Gaussian NB", selected):
                mark = perf_counter()
                scored = fitted[name](test).select(*PREDICTION_COLUMNS, *FEATURES).collect()
                scored.sort(key=lambda row: (row.submit_time, row.collection_id))
                test_report[name] = {
                    "evaluation_seconds": perf_counter() - mark,
                    "metrics": _metrics(scored),
                    "by_user": {
                        group: _metrics([row for row in scored if row.seen_user == seen])
                        for group, seen in (("seen", True), ("unseen", False))
                    },
                }
                writer.writerows((name, *(row[column] for column in PREDICTION_COLUMNS)) for row in scored)
                if name == selected:
                    case_rows = scored
        examples_report, sensitivity = _case_studies(spark, examples, case_rows, pipeline, fitted[selected])
        result = {
            "spark_version": spark.version,
            "seed": SEED,
            "label_mapping": {"0": CLASS_NAMES[0], "1": CLASS_NAMES[1]},
            "splits": split_summary,
            "features": FEATURES,
            "preprocessing": {
                "categorical": list(CATEGORICAL),
                "category_levels": dict(zip(CATEGORICAL, pipeline.stages[0].labelsArray)),
                "categorical_encoding": "training-only alphabetic indexing and one-hot with an unknown bucket",
                "scaled": ["priority"],
                "priority_training_mean": float(pipeline.stages[3].mean[0]),
                "priority_training_sample_std": float(pipeline.stages[3].std[0]),
                "binary": ["is_child_job", "has_machine_limit"],
                "user_role": "used only for test reporting; blank or missing users are unseen",
                "dimensions": width,
            },
            "settings": {
                "mlp": {"architectures": architectures, "solver": "l-bfgs", "max_iter": 100, "block_size": 128},
                "tree": {"impurity": "gini", "max_depth": 5},
                "gaussian_nb": {"variance_epsilon": 1e-9, "priors": "training class fractions"},
                "selection": "max validation macro-F1, then smaller hidden layer, test evaluated using original training-only fits",
                "pr_auc": "trapezoidal area; average precision is also reported",
                "confusion_matrix_order": "actual rows, predicted columns, FINISH then NON_FINISH",
                "score_export": "test_predictions.csv contains all held-out row scores; rank_score was used for AUC",
                "undefined": "AUC null for one-class groups, precision/recall/F1 zero for zero denominators",
            },
            "validation": validation_report,
            "selected_mlp": selected,
            "test": test_report,
            "examples": examples_report,
            "one_feature_sensitivity": sensitivity,
            "total_seconds": perf_counter() - started,
        }
        _write_outputs(out, result)
        return result
    finally:
        encoded.unpersist()
