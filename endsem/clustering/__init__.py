"""Discover task profiles from the first three eligible utilization windows."""

import csv
import json
from itertools import combinations
from time import perf_counter

import numpy as np
from pyspark.ml.clustering import BisectingKMeans, KMeans
from pyspark.ml.feature import StandardScaler, VectorAssembler
from pyspark.ml.functions import vector_to_array
from pyspark.sql import functions as F
from sklearn.metrics import adjusted_rand_score

from endsem.contracts import PROFILE, ROOT, SEED
from endsem.runtime import read

KEY = ["collection_id", "instance_index", "episode_id"]
SPLITS = ("train", "validation", "test")
SEEDS = (SEED, SEED + 1, SEED + 2)
K_VALUES = range(2, 7)
SLACK_CATEGORIES = ("cpu_only", "ram_only", "both", "neither")


def _key(row):
    return tuple(row[name] for name in KEY)


def _fit(algorithm, k, seed, frame):
    parameters = {"k": k, "seed": seed, "maxIter": 20, "distanceMeasure": "euclidean"}
    if algorithm == "K-means":
        estimator = KMeans(**parameters, initMode="k-means||")
    else:
        estimator = BisectingKMeans(**parameters, minDivisibleClusterSize=1.0)
    return estimator.fit(frame)


def _silhouette(x, assigned):
    """Exact squared Euclidean silhouette via cluster counts and moments."""
    groups = np.unique(assigned)
    if not 2 <= len(groups) < len(x):
        return None

    sq_norm = np.einsum("ij,ij->i", x, x)
    within = np.zeros(len(x))
    nearest_other = np.full(len(x), np.inf)
    nonsingleton = np.zeros(len(x), dtype=bool)
    for group in groups:
        own = assigned == group
        n = int(np.count_nonzero(own))
        sum_distance = n * sq_norm + sq_norm[own].sum() - 2 * (x @ x[own].sum(axis=0))
        sum_distance = np.maximum(sum_distance, 0)
        if n > 1:
            within[own] = sum_distance[own] / (n - 1)
            nonsingleton[own] = True
        nearest_other[~own] = np.minimum(nearest_other[~own], sum_distance[~own] / n)

    denominator = np.maximum(within, nearest_other)
    scores = np.zeros(len(x))
    np.divide(nearest_other - within, denominator, out=scores, where=nonsingleton & (denominator > 0))
    return float(scores.mean())


def _assignment(model, frame):
    rows = model.transform(frame).select(*KEY, "prediction").collect()
    return {_key(row): row.prediction for row in rows}


def _evaluate(keys, x, assignments, centers):
    labels = np.array([assignments[key] for key in keys], dtype=int)
    total = np.square(x - centers[labels]).sum()
    metrics = {
        "rows": len(x),
        "assigned_clusters": len(np.unique(labels)),
        "silhouette": _silhouette(x, labels),
        "wssse": float(total),
    }
    return labels, metrics


def _trials(training, validation, validation_keys, validation_x):
    trials, grouped, models = [], [], {}
    for algorithm in ("K-means", "Bisecting k-means"):
        for k in K_VALUES:
            fits, labels_by_seed = [], {}
            for seed in SEEDS:
                mark = perf_counter()
                model = _fit(algorithm, k, seed, training)
                train_seconds = perf_counter() - mark
                mark = perf_counter()
                centers = np.asarray(model.clusterCenters())
                labels, metrics = _evaluate(
                    validation_keys, validation_x, _assignment(model, validation), centers,
                )
                trial = {
                    "algorithm": algorithm,
                    "k": k,
                    "seed": seed,
                    "realized_k": len(centers),
                    "train_wssse": float(model.summary.trainingCost),
                    "train_seconds": train_seconds,
                    "validation_seconds": perf_counter() - mark,
                    "validation_silhouette": metrics["silhouette"],
                    "validation_wssse": metrics["wssse"],
                    "validation_clusters": metrics["assigned_clusters"],
                }
                trials.append(trial)
                fits.append(trial)
                labels_by_seed[seed] = labels
                models[algorithm, k, seed] = model, labels

            scores = [run["validation_silhouette"] for run in fits if run["validation_silhouette"] is not None]
            pair_scores = {
                f"{a}-{b}": float(adjusted_rand_score(labels_by_seed[a], labels_by_seed[b]))
                for a, b in combinations(SEEDS, 2)
            }
            grouped.append({
                "algorithm": algorithm,
                "k": k,
                "mean_validation_silhouette": float(np.mean(scores)) if scores else None,
                "sd_validation_silhouette": float(np.std(scores)) if scores else None,
                "mean_validation_wssse": float(np.mean([run["validation_wssse"] for run in fits])),
                "mean_train_wssse": float(np.mean([run["train_wssse"] for run in fits])),
                "mean_validation_pairwise_ari": float(np.mean(list(pair_scores.values()))),
                "validation_pairwise_ari": pair_scores,
                "valid_trials": len(scores),
                "eligible": len(scores) == len(SEEDS) and all(run["realized_k"] == k for run in fits),
            })

    eligible = [candidate for candidate in grouped if candidate["eligible"]]
    if not eligible:
        raise ValueError("Every clustering candidate had an undefined validation silhouette or incomplete fit")
    winner = min(eligible, key=lambda x: (
        -x["mean_validation_silhouette"], x["k"], -x["mean_validation_pairwise_ari"], x["algorithm"],
    ))
    selection = min(
        (run for run in trials if (run["algorithm"], run["k"]) == (winner["algorithm"], winner["k"])),
        key=lambda run: (-run["validation_silhouette"], run["seed"]),
    )
    model, labels = models[selection["algorithm"], selection["k"], selection["seed"]]
    return trials, grouped, selection, model, labels


def _retrospective_flags():
    """Read the fixed historical flag at task grain and exclude conflicting duplicates."""
    path = ROOT / "outputs" / "tables" / "02_task_level_features.csv"
    if not path.is_file():
        return {}, {"file": path.name, "source_rows": 0, "status": "missing"}
    flags, conflicts = {}, set()
    n_rows = 0
    with path.open(newline="", encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            n_rows += 1
            flag = row["is_slack_hog"]
            if flag not in ("0", "1"):
                continue
            key = int(row["collection_id"]), int(row["instance_index"])
            cpu_slack = float(row["cpu_util_ratio"] or "nan") < 0.2
            ram_slack = float(row["mem_util_ratio"] or "nan") < 0.2
            value = (cpu_slack, ram_slack)
            if (cpu_slack or ram_slack) != bool(int(flag)):
                conflicts.add(key)
            if key in flags and flags[key] != value:
                conflicts.add(key)
            flags[key] = value
    for key in conflicts:
        del flags[key]
    return flags, {
        "file": "outputs/tables/02_task_level_features.csv",
        "source_rows": n_rows,
        "source_task_keys": len(flags),
        "excluded_conflicting_task_keys": len(conflicts),
        "flag": "is_slack_hog, full-history mean use divided by request below 0.20 for CPU or memory",
        "status": "available",
    }


def _fixture_retrospective_flags(spark, path):
    """Construct a retrospective analog for fixture IDs absent from the saved report table."""
    windows = read(spark, path)
    rows = (windows.groupBy(*KEY[:2]).agg(
        (F.bround(F.avg("avg_cpus") / F.avg("req_cpus"), 12) < 0.2).alias("cpu_slack"),
        (F.bround(F.avg("avg_mem") / F.avg("req_mem"), 12) < 0.2).alias("ram_slack"),
    ).collect())
    return {
        (row.collection_id, row.instance_index): (row.cpu_slack, row.ram_slack)
        for row in rows
    }, {
        "file": "task_windows",
        "source_task_keys": len(rows),
        "flag": "fallback: full supplied window history, mean use / mean request below 0.20",
        "status": "fallback_no_saved_key_overlap",
    }


def _test_profiles(spark, data, model, train, test, scaler):
    centers = np.asarray(model.clusterCenters())
    test_rows = model.transform(test).select(
        *KEY, "cutoff_time", "prediction", *PROFILE, vector_to_array("features").alias("x"),
    ).collect()
    test_rows.sort(key=_key)
    test_keys = [_key(row) for row in test_rows]
    scaled = np.array([row.x for row in test_rows])
    labels, metrics = _evaluate(
        test_keys, scaled, {_key(row): row.prediction for row in test_rows}, centers,
    )
    raw = np.array([[row[name] for name in PROFILE] for row in test_rows])
    centroid_raw = centers * np.asarray(scaler.std) + np.asarray(scaler.mean)
    flags, source = _retrospective_flags()
    if not any(key[:2] in flags for key in test_keys) and (data / "task_windows").is_file():
        flags, source = _fixture_retrospective_flags(spark, data / "task_windows")
    training_examples = None
    profiles, crosstab = [], []
    for cluster in range(len(centers)):
        take = np.flatnonzero(labels == cluster)
        cluster_raw = raw[take]
        count = len(take)
        matched = [flags.get(test_keys[i][:2]) for i in take]
        breakdown = dict(zip(SLACK_CATEGORIES, [
            matched.count(category) for category in ((True, False), (False, True), (True, True), (False, False))
        ]))
        count_0 = breakdown["neither"]
        count_1 = sum(breakdown[category] for category in SLACK_CATEGORIES[:3])
        crosstab.append({
            "cluster": cluster,
            "test_rows": count,
            "flag_0": count_0,
            "flag_1": count_1,
            "flag_unmatched": count - count_0 - count_1,
            "fraction_flag_1_among_matched": count_1 / (count_1 + count_0) if count_1 + count_0 else None,
            **breakdown,
        })
        if count:
            distances = np.square(scaled[take] - centers[cluster]).sum(axis=1)
            index = int(np.argmin(distances))
            nearest = test_rows[take[index]]
            distance = float(np.sqrt(distances[index]))
        else:
            if training_examples is None:
                training_examples = model.transform(train).select(
                    *KEY, "cutoff_time", "prediction", *PROFILE, vector_to_array("features").alias("x"),
                ).collect()
            candidates = [row for row in training_examples if row.prediction == cluster]
            if not candidates:
                raise ValueError(f"Fitted center {cluster} has no assigned examples")
            nearest = min(candidates, key=lambda row: (np.square(np.asarray(row.x) - centers[cluster]).sum(), _key(row)))
            distance = float(np.linalg.norm(np.asarray(nearest.x) - centers[cluster]))

        profiles.append({
            "cluster": cluster,
            "test_rows": count,
            "test_fraction": count / len(test_rows),
            "training_center_scaled": dict(zip(PROFILE, centers[cluster].tolist())),
            "training_center_original": dict(zip(PROFILE, centroid_raw[cluster].tolist())),
            "test_mean": dict(zip(PROFILE, cluster_raw.mean(axis=0).tolist())) if count else None,
            "test_median": dict(zip(PROFILE, np.median(cluster_raw, axis=0).tolist())) if count else None,
            "test_wssse": float(np.square(scaled[take] - centers[cluster]).sum()),
            "nearest_real_task": {
                **{name: nearest[name] for name in KEY},
                "split": "test" if count else "train",
                "cutoff_time": nearest.cutoff_time,
                "distance_to_center_scaled_euclidean": distance,
                "values": {name: nearest[name] for name in PROFILE},
            },
        })
    source.update({
        "matched_test_rows": sum(row["flag_0"] + row["flag_1"] for row in crosstab),
        "unmatched_test_rows": sum(row["flag_unmatched"] for row in crosstab),
        "role": "retrospective test cross-tab only, excluded from preprocessing, training and selection",
    })
    return metrics, profiles, crosstab, source, (test_rows, raw, labels)


def _write_assignments(path, rows, labels, centers):
    inputs = (*KEY, "cutoff_time", *PROFILE)
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow((*inputs, "cluster", "distance_to_center_scaled_euclidean"))
        for row, label in zip(rows, labels, strict=True):
            distance = float(np.linalg.norm(np.asarray(row.x) - centers[label]))
            writer.writerow((*(row[name] for name in inputs), int(label), distance))


def _write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def _plot(out, result, raw, labels):
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    from matplotlib.ticker import PercentFormatter

    colors = ("#227a68", "#a55221", "#5e5a9c", "#8c3c62", "#3371a1", "#777627")
    fig = Figure(figsize=(15.7, 5.1), layout="constrained")
    FigureCanvasAgg(fig)
    axes = fig.subplots(1, 3)
    fig.set_facecolor("#f5f7f5")
    for ax in axes:
        ax.set_facecolor("#f5f7f5")
        ax.spines[["top", "right"]].set_visible(False)
        ax.spines[["bottom", "left"]].set_color("#9fb1ab")
        ax.grid(axis="y", color="#dbe5df", linewidth=0.8, zorder=0)
        ax.set_axisbelow(True)

    ax = axes[0]
    for discoverer, color in zip(("K-means", "Bisecting k-means"), colors):
        candidates = [row for row in result["validation_grid"] if row["algorithm"] == discoverer]
        means = [row["mean_validation_silhouette"] if row["eligible"] else np.nan for row in candidates]
        errors = [row["sd_validation_silhouette"] if row["eligible"] else np.nan for row in candidates]
        ax.errorbar(list(K_VALUES), means, yerr=errors, color=color, label=discoverer, marker="o", capsize=4)
    ax.set_xticks(list(K_VALUES))
    ax.set(xlabel="Requested clusters", ylabel="Squared-Euclidean silhouette", title="Validation across three seeds")
    ax.legend(frameon=False, loc="best")

    ax = axes[1]
    for cluster, color in enumerate(colors[:result["selected"]["realized_k"]]):
        members = labels == cluster
        ax.scatter(
            np.log1p(raw[members, 0]), np.log1p(raw[members, 2]), s=14, alpha=0.46,
            color=color, linewidth=0, label=f"Cluster {cluster} · {members.sum():,}",
        )
    ax.set(xlabel="log(1 + mean CPU use/request)", ylabel="log(1 + mean RAM use/request)",
           title="Held-out profiles by assigned cluster")
    ax.legend(frameon=True, loc="best", fontsize=8, markerscale=1.4)

    ax = axes[2]
    retrospective = result["retrospective"]["test_crosstab"]
    matched = np.array([row["flag_0"] + row["flag_1"] for row in retrospective])
    offsets = np.zeros(len(retrospective))
    positions = np.arange(len(retrospective))
    for category, color, label in zip(
        SLACK_CATEGORIES, ("#b87536", "#56808e", "#7a534f", "#d9e6df"), ("CPU only", "RAM only", "Both", "Neither"),
    ):
        fraction = np.zeros(len(retrospective))
        np.divide([row[category] for row in retrospective], matched, out=fraction, where=matched > 0)
        ax.barh(positions, fraction, left=offsets, label=label, color=color, height=.56)
        offsets += fraction
    ax.set_yticks(positions, [f"C{row['cluster']} · n={n:,}" for row, n in zip(retrospective, matched)])
    ax.invert_yaxis()
    ax.set(xlim=(0, 1), title="Retrospective slack below 20%", xlabel="Share among matched held-out tasks")
    ax.xaxis.set_major_formatter(PercentFormatter(1.0))
    ax.grid(False)
    ax.legend(frameon=False, loc="upper center", bbox_to_anchor=(.5, -.18), ncols=2, fontsize=8)
    fig.suptitle(
        f"Early task utilization  |  {result['selected']['algorithm']}, k={result['selected']['k']}",
        fontsize=17, fontweight="semibold", color="#162e36",
    )
    fig.savefig(out / "cluster_evidence.png", dpi=180)


def run(spark, data, out):
    started = perf_counter()
    out.mkdir(parents=True, exist_ok=True)
    profiles = read(spark, data / "task_profiles")
    summary_rows = profiles.groupBy("split").agg(
        F.count("*").alias("rows"),
        F.min("cutoff_time").alias("first_cutoff_time"),
        F.max("cutoff_time").alias("last_cutoff_time"),
    ).collect()
    splits = {row.split: row.asDict() for row in summary_rows}
    if set(splits) != set(SPLITS):
        raise ValueError("Clustering requires train, validation, and test splits")
    for earlier, later in zip(SPLITS, SPLITS[1:]):
        if splits[earlier]["last_cutoff_time"] >= splits[later]["first_cutoff_time"]:
            raise ValueError("Clustering splits must have disjoint chronological cutoffs")

    assembled = VectorAssembler(inputCols=PROFILE, outputCol="ratios").transform(profiles)
    scaler = StandardScaler(inputCol="ratios", outputCol="features", withMean=True, withStd=True).fit(
        assembled.where(F.col("split") == "train"),
    )
    scaled = scaler.transform(assembled).select(*KEY, "cutoff_time", "split", *PROFILE, "features").persist()
    try:
        training = scaled.where(F.col("split") == "train")
        validation = scaled.where(F.col("split") == "validation")
        test = scaled.where(F.col("split") == "test")
        validation_rows = validation.select(
            *KEY, "cutoff_time", *PROFILE, vector_to_array("features").alias("x"),
        ).collect()
        validation_rows.sort(key=_key)
        validation_keys = [_key(row) for row in validation_rows]
        validation_x = np.array([row.x for row in validation_rows])
        if len(validation_keys) != len(set(validation_keys)):
            raise ValueError("Clustering profile keys are duplicated in validation")
        trials, candidates, selected, model, validation_labels = _trials(training, validation, validation_keys, validation_x)
        mark = perf_counter()
        test_metrics, test_profiles, crosstab, flag, test_data = _test_profiles(
            spark, data, model, training, test, scaler,
        )
        test_rows, raw, labels = test_data
        test_metrics["evaluation_seconds"] = perf_counter() - mark
        centers = np.asarray(model.clusterCenters())
        _write_assignments(out / "validation_assignments.csv", validation_rows, validation_labels, centers)
        _write_assignments(out / "test_assignments.csv", test_rows, labels, centers)
        result = {
            "spark_version": spark.version,
            "seeds": SEEDS,
            "splits": {split: splits[split] for split in SPLITS},
            "features": PROFILE,
            "scaler_training_mean": dict(zip(PROFILE, scaler.mean.toArray().tolist())),
            "scaler_training_sample_std": dict(zip(PROFILE, scaler.std.toArray().tolist())),
            "settings": {
                "algorithms": ["Spark K-means (k-means||)", "Spark bisecting k-means"],
                "k_values": list(K_VALUES),
                "max_iter": 20,
                "distance": "Euclidean in fit; squared Euclidean in silhouette and WSSSE",
                "silhouette": "mean of per-task squared Euclidean silhouettes, singletons contribute 0",
                "selection": "mean validation silhouette across complete seed trials, then smaller k, higher mean pairwise validation ARI, algorithm name; best validation seed then smaller seed",
                "validation_variability": "population standard deviation across seeds",
                "wssse": "sum of squared Euclidean distances to the fitted model's assigned center",
                "nearest": "nearest task assigned to the center from test, with training fallback for empty test clusters",
                "assignment_export": "validation_assignments.csv and test_assignments.csv contain rows from the selected fit",
            },
            "trials": trials,
            "validation_grid": candidates,
            "selected": selected,
            "test": test_metrics,
            "profiles": test_profiles,
            "retrospective": {"source": flag, "test_crosstab": crosstab},
            "total_seconds": perf_counter() - started,
        }
        (out / "summary.json").write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
        _write_csv(out / "cluster_grid.csv", trials)
        _write_csv(out / "cluster_validation_summary.csv", [
            {key: value for key, value in row.items() if key != "validation_pairwise_ari"}
            for row in candidates
        ])
        _write_csv(out / "cluster_profiles.csv", [
            {
                "cluster": profile["cluster"],
                "test_rows": profile["test_rows"],
                "test_fraction": profile["test_fraction"],
                "test_wssse": profile["test_wssse"],
                **{f"training_center_{name}": profile["training_center_original"][name] for name in PROFILE},
                **{f"test_median_{name}": (profile["test_median"] or {}).get(name) for name in PROFILE},
                **{f"nearest_{key}": profile["nearest_real_task"][key] for key in (*KEY, "split", "distance_to_center_scaled_euclidean")},
            }
            for profile in test_profiles
        ])
        _write_csv(out / "retrospective_flags.csv", crosstab)
        _plot(out, result, raw, labels)
        return result
    finally:
        scaled.unpersist()
